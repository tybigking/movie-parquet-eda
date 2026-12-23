"""Chronological regression experiments with preprocessing fitted inside each fold."""
from __future__ import annotations

from collections import Counter
from importlib.metadata import version

import joblib
import numpy as np
import pandas as pd
from scipy import sparse
from sklearn.base import BaseEstimator, TransformerMixin, clone
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import RandomForestRegressor
from sklearn.feature_extraction import DictVectorizer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from src.config import ROOT, file_hash, load_config, write_json

NUMERIC = ["budget_log", "runtime_clean", "release_year", "month_sin", "month_cos", "budget_missing", "runtime_missing"]
INPUT_COLUMNS = NUMERIC + ["original_language", "genre_ids", "country_codes", "director_ids", "top_cast_ids"]


class MovieFeatures(TransformerMixin, BaseEstimator):
    """Train-only medians, vocabularies and rare-person filtering; unknown tags are ignored."""

    def __init__(self, people: bool = False, minimum_person_works: int = 3):
        self.people = people
        self.minimum_person_works = minimum_person_works

    def _records(self, frame: pd.DataFrame) -> list[dict]:
        records = []
        for row in frame.itertuples(index=False):
            values = {f"genre:{value}": 1.0 for value in row.genre_ids}
            values.update({f"country:{value}": 1.0 for value in row.country_codes})
            if self.people:
                values.update({f"director:{pid}": 1.0 for pid in row.director_ids if pid in self.directors_})
                values.update({f"actor:{pid}": 1.0 for pid in row.top_cast_ids if pid in self.actors_})
            records.append(values)
        return records

    def fit(self, X: pd.DataFrame, y=None):
        self.numeric_ = Pipeline([("impute", SimpleImputer(strategy="median", keep_empty_features=True)),
                                  ("scale", StandardScaler(with_mean=False))]).fit(X[NUMERIC])
        self.language_ = OneHotEncoder(handle_unknown="ignore", min_frequency=5, sparse_output=True).fit(X[["original_language"]])
        self.directors_ = {pid for pid, count in Counter(pid for values in X.director_ids for pid in set(values)).items() if count >= self.minimum_person_works}
        self.actors_ = {pid for pid, count in Counter(pid for values in X.top_cast_ids for pid in set(values)).items() if count >= self.minimum_person_works}
        self.tags_ = DictVectorizer(sparse=True).fit(self._records(X))
        self.n_features_in_ = len(X.columns)
        return self

    def transform(self, X: pd.DataFrame):
        return sparse.hstack([sparse.csr_matrix(self.numeric_.transform(X[NUMERIC])),
                              self.language_.transform(X[["original_language"]]),
                              self.tags_.transform(self._records(X))], format="csr")

    def get_feature_names_out(self, input_features=None):
        return np.array(NUMERIC + list(self.language_.get_feature_names_out()) + list(self.tags_.get_feature_names_out()), dtype=object)


def chronological_split(movies: pd.DataFrame, fraction: float = 0.8) -> tuple[pd.DataFrame, pd.DataFrame]:
    if not 0 < fraction < 1 or movies.release_date.isna().any():
        raise ValueError("时间划分要求有效日期和 0—1 之间的开发集比例。")
    ordered = movies.sort_values(["release_date", "id"])
    cutoff = ordered.iloc[int(len(ordered) * fraction)].release_date
    development, test = ordered.loc[ordered.release_date.lt(cutoff)].copy(), ordered.loc[ordered.release_date.ge(cutoff)].copy()
    if development.empty or test.empty:
        raise ValueError("唯一上映日期不足，无法创建严格的时间开发/测试集。")
    return development, test


def date_folds(movies: pd.DataFrame, n_splits: int = 3) -> list[tuple[np.ndarray, np.ndarray]]:
    dates = np.sort(movies.release_date.unique())
    chunks = np.array_split(dates, n_splits + 1)
    if any(len(chunk) == 0 for chunk in chunks):
        raise ValueError("唯一日期不足，无法生成扩展时间验证窗口。")
    return [(np.flatnonzero(movies.release_date.lt(chunks[i][0]).to_numpy()),
             np.flatnonzero(movies.release_date.between(chunks[i][0], chunks[i][-1]).to_numpy()))
            for i in range(1, n_splits + 1)]


def metrics(actual, predicted) -> dict[str, float]:
    return {"MAE": float(mean_absolute_error(actual, predicted)),
            "RMSE": float(np.sqrt(mean_squared_error(actual, predicted))),
            "R2": float(r2_score(actual, predicted))}


def _pipeline(spec: dict, seed: int) -> Pipeline:
    if spec["family"] == "均值基准":
        regressor = DummyRegressor(strategy="mean")
    elif spec["family"].startswith("Ridge"):
        regressor = Ridge(alpha=spec["alpha"], solver="lsqr")
    else:
        regressor = RandomForestRegressor(n_estimators=spec["estimators"], random_state=seed, n_jobs=2,
                                          min_samples_leaf=spec["leaf"], max_depth=spec["depth"], max_features=0.8)
    return Pipeline([("features", MovieFeatures(people=spec.get("people", False),
                                                minimum_person_works=load_config()["model"]["person_minimum_works"])),
                     ("regressor", regressor)])


def _candidates() -> list[dict]:
    settings = load_config()["model"]
    result = [{"family": "均值基准", "name": "mean"}]
    result += [{"family": "Ridge", "name": f"ridge-{alpha}", "alpha": alpha} for alpha in settings["ridge_alphas"]]
    result += [{"family": "随机森林", "name": f"forest-{row['leaf']}-{row['depth']}", "leaf": row["leaf"],
                "depth": row["depth"], "estimators": settings["forest_estimators"]} for row in settings["forest_configs"]]
    result += [{"family": "Ridge + 人物", "name": f"ridge-people-{alpha}", "alpha": alpha, "people": True} for alpha in settings["person_ridge_alphas"]]
    return result


def grouped_importance(pipeline: Pipeline, X: pd.DataFrame, y: pd.Series, seed: int, repeats: int = 5) -> pd.DataFrame:
    groups = {"预算": ["budget_log", "budget_missing"], "片长": ["runtime_clean", "runtime_missing"],
              "上映年": ["release_year"], "上映月份": ["month_sin", "month_cos"],
              "原始语言": ["original_language"], "类型": ["genre_ids"], "制片国家": ["country_codes"]}
    if pipeline.named_steps["features"].people:
        groups.update({"导演": ["director_ids"], "主要演员": ["top_cast_ids"]})
    baseline = mean_absolute_error(y, pipeline.predict(X))
    rng = np.random.default_rng(seed)
    result = []
    for name, columns in groups.items():
        changes = []
        for _ in range(repeats):
            shuffled = X.copy()
            permutation = rng.permutation(len(X))
            for col in columns:
                shuffled[col] = X[col].iloc[permutation].to_list()
            changes.append(mean_absolute_error(y, pipeline.predict(shuffled)) - baseline)
        result.append({"feature": name, "mae_increase": float(np.mean(changes)), "std": float(np.std(changes)), "validation_rows": len(X)})
    return pd.DataFrame(result).sort_values("mae_increase", ascending=False)


def train_models(tables: dict, manifest: dict) -> dict:
    config = load_config()["model"]
    movies = tables["movies"].loc[tables["movies"].model_eligible].copy()
    development, test = chronological_split(movies, config["development_fraction"])
    folds = date_folds(development, config["validation_folds"])
    X, y = development[INPUT_COLUMNS], development.vote_average
    candidates = _candidates()
    records, fold_records = [], []
    for spec in candidates:
        scores = []
        for number, (train_indices, validation_indices) in enumerate(folds, 1):
            pipeline = _pipeline(spec, config["seed"])
            pipeline.fit(X.iloc[train_indices], y.iloc[train_indices])
            result = metrics(y.iloc[validation_indices], pipeline.predict(X.iloc[validation_indices]))
            scores.append(result)
            fold_records.append({"candidate": spec["name"], "family": spec["family"], "fold": number,
                                 "train_rows": len(train_indices), "validation_rows": len(validation_indices),
                                 "train_end": str(development.iloc[train_indices].release_date.max().date()),
                                 "validation_start": str(development.iloc[validation_indices].release_date.min().date()),
                                 "validation_end": str(development.iloc[validation_indices].release_date.max().date()), **result})
        records.append({"candidate": spec["name"], "family": spec["family"],
                        "cv_MAE": float(np.mean([row["MAE"] for row in scores])),
                        "cv_MAE_std": float(np.std([row["MAE"] for row in scores])),
                        "cv_RMSE": float(np.mean([row["RMSE"] for row in scores]))})
        print(f"Validated {spec['name']}: MAE={records[-1]['cv_MAE']:.4f}", flush=True)
    cv_results = pd.DataFrame(records).sort_values(["cv_MAE", "candidate"])
    best_by_family = cv_results.drop_duplicates("family")
    chosen_name = str(cv_results.iloc[0].candidate)
    final_models, comparisons = {}, []
    for row in best_by_family.itertuples(index=False):
        spec = next(spec for spec in candidates if spec["name"] == row.candidate)
        pipeline = _pipeline(spec, config["seed"]).fit(X, y)
        prediction = pipeline.predict(test[INPUT_COLUMNS])
        result = metrics(test.vote_average, prediction)
        comparisons.append({"model": spec["family"], "candidate": spec["name"], "selected": spec["name"] == chosen_name,
                            "cv_MAE": row.cv_MAE, "cv_MAE_std": row.cv_MAE_std, **result,
                            "train_rows": len(development), "test_rows": len(test)})
        final_models[spec["name"]] = pipeline
    chosen = final_models[chosen_name]
    predicted = chosen.predict(test[INPUT_COLUMNS])
    output = test[["id", "title", "release_year", "vote_average"]].copy()
    output["predicted"] = predicted
    output["display_prediction"] = np.clip(predicted, 0, 10)
    output["residual"] = predicted - test.vote_average
    output["absolute_error"] = output.residual.abs()
    last_train, last_valid = folds[-1]
    explanation_model = clone(chosen).fit(X.iloc[last_train], y.iloc[last_train])
    importance = grouped_importance(explanation_model, X.iloc[last_valid], y.iloc[last_valid], config["seed"], config["permutation_repeats"])
    split_table = movies[["id", "release_date"]].copy()
    split_table["partition"] = np.where(split_table.id.isin(development.id), "development", "test")
    for number, (train_indices, validation_indices) in enumerate(folds, 1):
        split_table[f"fold_{number}"] = "unused"
        split_table.loc[split_table.id.isin(development.iloc[train_indices].id), f"fold_{number}"] = "train"
        split_table.loc[split_table.id.isin(development.iloc[validation_indices].id), f"fold_{number}"] = "validation"
    reports = ROOT / "reports"
    reports.mkdir(exist_ok=True)
    for name, frame in [("model_cv", cv_results), ("model_folds", pd.DataFrame(fold_records)),
                        ("model_metrics", pd.DataFrame(comparisons)), ("model_predictions", output),
                        ("feature_importance", importance), ("model_splits", split_table)]:
        frame.to_csv(reports / f"{name}.csv", index=False, encoding="utf-8-sig")
    grouped_errors = output.groupby("release_year").absolute_error.agg(count="size", MAE="mean").reset_index()
    grouped_errors["small_sample"] = grouped_errors["count"] < 20
    grouped_errors.to_csv(reports / "model_errors_by_year.csv", index=False, encoding="utf-8-sig")
    tagged = test[["id", "genre_names"]].explode("genre_names").merge(output[["id", "absolute_error"]], on="id")
    tagged.groupby("genre_names").absolute_error.agg(count="size", MAE="mean").to_csv(reports / "model_errors_by_genre.csv", encoding="utf-8-sig")
    intervals = output.assign(score_band=pd.cut(output.vote_average, bins=[0, 5, 6, 7, 8, 10], include_lowest=True))
    intervals.groupby("score_band", observed=True).absolute_error.agg(count="size", MAE="mean").to_csv(reports / "model_errors_by_score.csv", encoding="utf-8-sig")
    selected = next(row for row in comparisons if row["selected"])
    baseline = next(row for row in comparisons if row["model"] == "均值基准")
    summary = {"data_version": manifest["data_version"], "selected_candidate": chosen_name,
               "selected_model": selected["model"], "selection_rule": "开发集三组扩展时间验证的平均 MAE 最小；测试集不参与模型选择",
               "model_samples": len(movies), "development_rows": len(development), "test_rows": len(test),
               "development_start": str(development.release_date.min().date()), "development_end": str(development.release_date.max().date()),
               "test_start": str(test.release_date.min().date()), "test_end": str(test.release_date.max().date()),
               "candidate_parameters": candidates, "input_columns": INPUT_COLUMNS, "target": "vote_average",
               "seed": config["seed"], "selected_metrics": selected, "baseline_metrics": baseline,
               "MAE_improvement_over_baseline": baseline["MAE"] - selected["MAE"],
               "raw_metrics": metrics(test.vote_average, predicted),
               "clipped_metrics": metrics(test.vote_average, np.clip(predicted, 0, 10)),
               "feature_count": len(chosen.named_steps["features"].get_feature_names_out()),
               "versions": {pkg: version(pkg) for pkg in ["numpy", "pandas", "scikit-learn", "scipy", "joblib"]}}
    artifacts = ROOT / "artifacts"
    artifacts.mkdir(exist_ok=True)
    joblib.dump({"pipeline": chosen, "metadata": summary}, artifacts / "rating_model.joblib", compress=3)
    summary["model_sha256"] = file_hash(artifacts / "rating_model.joblib")
    write_json(reports / "model_summary.json", summary)
    regressor = chosen.named_steps["regressor"]
    if hasattr(regressor, "coef_"):
        pd.DataFrame({"feature": chosen.named_steps["features"].get_feature_names_out(), "coefficient": regressor.coef_}).to_csv(reports / "model_coefficients.csv", index=False, encoding="utf-8-sig")
    _write_model_report(summary, comparisons)
    return summary


def _write_model_report(summary: dict, comparisons: list[dict]) -> None:
    lines = ["# 评分预测与影响因素实验报告", "", f"数据版本：`{summary['data_version']}`。", "",
             f"有效模型样本 {summary['model_samples']} 部；开发集 {summary['development_rows']} 部（{summary['development_start']}—{summary['development_end']}），最终测试集 {summary['test_rows']} 部（{summary['test_start']}—{summary['test_end']}）。同一上映日期不跨分区。", "",
             "开发集内进行三组扩展时间验证。每折独立拟合缺失值中位数、标准化、语言编码、标签词表和人物频次；最终测试集不参与参数或模型选择。", "",
             "| 模型 | 验证 MAE | 测试 MAE | 测试 RMSE | 测试 R² |", "| --- | ---: | ---: | ---: | ---: |"]
    for row in comparisons:
        lines.append(f"| {row['model']} | {row['cv_MAE']:.4f} | {row['MAE']:.4f} | {row['RMSE']:.4f} | {row['R2']:.4f} |")
    lines += ["", f"按验证 MAE 选用 **{summary['selected_model']}**（`{summary['selected_candidate']}`），测试 MAE 相对均值基准减少 {summary['MAE_improvement_over_baseline']:.4f} 分。", "",
              "## 影响因素与误差", "", "`feature_importance.csv` 是最后一个开发验证窗口的分组置换重要性，预算值与缺失标记、月份正余弦分别联动打乱。数值表示置换后 MAE 增量，允许出现负值；该结果说明模型依赖，不证明因果。",
              "测试误差分别按年份、类型和真实评分区间输出；小样本分组不作强结论。正式指标使用未裁剪输出，页面显示可限制在 0—10；裁剪前后指标均保存在 model_summary.json。", "",
              "## 实验边界", "", "主特征排除票房、热度、票数、电影 ID、片名和任何评分派生值。人物扩展只使用训练折内有至少 3 部作品的导演/主要演员 ID，不计算全量人物平均评分。",
              "该文件是静态历史快照，无法重建元数据的历史版本与可用时点。因此结论是历史样本评分估计，尚未验证真实新片上映前预测能力。模型估计不是评分承诺，也不能解释为因果效应。", ""]
    (ROOT / "reports" / "MODELING.md").write_text("\n".join(lines), encoding="utf-8")
