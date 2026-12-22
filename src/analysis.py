"""Shared filtering and aggregation rules used by both reports and pages."""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.config import load_config


def filter_movies(movies: pd.DataFrame, years: tuple[int, int] | None = None,
                  genres: list[str] | None = None, languages: list[str] | None = None,
                  minimum_votes: int = 0, released_only: bool = True,
                  include_unknown_year: bool = True) -> pd.DataFrame:
    mask = pd.Series(True, index=movies.index)
    if released_only:
        mask &= movies.is_released
    if years is not None:
        mask &= movies.release_year.between(*years) | (movies.release_year.isna() & include_unknown_year)
    if genres:
        selected = set(genres)
        mask &= movies.genre_names.map(lambda values: bool(selected.intersection(values)))
    if languages:
        mask &= movies.original_language.isin(languages)
    mask &= movies.vote_count.ge(minimum_votes)
    return movies.loc[mask].copy()


def scored(movies: pd.DataFrame) -> pd.DataFrame:
    return movies.loc[movies.has_score].copy()


def score_prior(all_movies: pd.DataFrame) -> float:
    values = all_movies.loc[all_movies.is_released & all_movies.has_score, "vote_average"]
    if values.empty:
        raise ValueError("没有可计算榜单评分基准的电影。")
    return float(values.mean())


def add_weighted_score(movies: pd.DataFrame, prior: float, smoothing: float = 50) -> pd.DataFrame:
    if smoothing <= 0 or not np.isfinite(prior):
        raise ValueError("平滑参数必须大于 0，评分先验必须为有限值。")
    result = movies.copy()
    votes = result.vote_count.clip(lower=0).fillna(0)
    result["weighted_score"] = ((votes * result.vote_average + smoothing * prior) / (votes + smoothing)).where(result.has_score)
    return result


def top_movies(movies: pd.DataFrame, prior: float, metric: str = "weighted_score",
               minimum_votes: int | None = None, k: int = 10, smoothing: float | None = None) -> pd.DataFrame:
    settings = load_config()["analysis"]
    minimum_votes = settings["minimum_votes"] if minimum_votes is None else minimum_votes
    smoothing = settings["smoothing"] if smoothing is None else smoothing
    if metric not in {"weighted_score", "vote_average", "revenue", "popularity"}:
        raise ValueError(f"未知榜单指标：{metric}")
    result = add_weighted_score(movies, prior, smoothing)
    if metric in {"weighted_score", "vote_average"}:
        result = result.loc[result.has_score & result.vote_count.ge(minimum_votes)]
    elif metric == "revenue":
        result = result.loc[result.revenue.gt(0)]
    else:
        result = result.loc[result.popularity.ge(0)]
    return result.sort_values([metric, "vote_count", "id"], ascending=[False, False, True]).head(k).copy()


def period_summary(movies: pd.DataFrame, period: str = "release_year", minimum: int | None = None) -> pd.DataFrame:
    minimum = load_config()["analysis"]["period_minimum"] if minimum is None else minimum
    valid = movies.dropna(subset=[period])
    count = valid.groupby(period).id.nunique().rename("count")
    ratings = scored(valid).groupby(period).vote_average.agg(score_count="size", mean_score="mean", median_score="median")
    result = count.to_frame().join(ratings).reset_index()
    result[period] = result[period].astype(int)
    result["score_count"] = result.score_count.fillna(0).astype(int)
    result["small_sample"] = result.score_count.lt(minimum)
    result["trend_score"] = result.mean_score.where(~result.small_sample)
    result = result.sort_values(period)
    result.attrs["minimum"] = minimum
    result.attrs["released_only"] = bool(movies.is_released.all())
    return result


def group_summary(movies: pd.DataFrame, relations: pd.DataFrame,
                  key: str, label: str = "name") -> pd.DataFrame:
    relation = relations.drop_duplicates(["movie_id", key])
    joined = relation.merge(movies[["id", "vote_average", "has_score"]], left_on="movie_id", right_on="id", validate="many_to_one")
    counts = joined.groupby(key).movie_id.nunique().rename("count")
    scores = joined.loc[joined.has_score].groupby(key).vote_average.agg(score_count="size", mean_score="mean", median_score="median")
    labels = relation.drop_duplicates(key).set_index(key)[label].rename("name")
    result = counts.to_frame().join(scores).join(labels).reset_index().rename(columns={key: "group_id"})
    result["score_count"] = result.score_count.fillna(0).astype(int)
    return result.sort_values(["count", "group_id"], ascending=[False, True])


def language_summary(movies: pd.DataFrame) -> pd.DataFrame:
    relations = movies[["id", "original_language"]].rename(columns={"id": "movie_id", "original_language": "language"})
    relations["name"] = relations.language
    return group_summary(movies, relations, "language")


def decade_genres(movies: pd.DataFrame, genres: pd.DataFrame, proportion: bool = False) -> pd.DataFrame:
    joined = genres.drop_duplicates(["movie_id", "genre_id"]).merge(movies[["id", "decade"]].dropna(),
                                                                  left_on="movie_id", right_on="id", validate="many_to_one")
    result = joined.pivot_table(index="label", columns="decade", values="movie_id", aggfunc="nunique", fill_value=0)
    result.columns = result.columns.astype(int)
    if proportion:
        # Denominator is all selected movies in the decade, including unknown genre.
        denominator = movies.dropna(subset=["decade"]).groupby("decade").id.nunique()
        result = result.div(denominator, axis=1) * 100
    return result.sort_index(axis=1)


def correlation_frame(movies: pd.DataFrame) -> pd.DataFrame:
    frame = scored(movies)
    return pd.DataFrame({"评分": frame.vote_average, "预算（对数）": np.log1p(frame.budget_clean),
                         "片长": frame.runtime_clean, "上映年": frame.release_year,
                         "正票房（对数）": np.log1p(frame.revenue.where(frame.revenue.gt(0))),
                         "热度（对数）": np.log1p(frame.popularity.clip(lower=0)),
                         "票数（对数）": np.log1p(frame.vote_count)})


def export_analysis(tables: dict, manifest: dict) -> dict:
    from src.charts import analysis_figures, export_html
    from src.config import ROOT, write_json

    config = load_config()["analysis"]
    movies = filter_movies(tables["movies"])
    prior = score_prior(tables["movies"])
    aggregates = {
        "yearly": period_summary(movies), "decades": period_summary(movies, "decade"),
        "genres": group_summary(movies, tables["movie_genres"], "genre_id", "label"),
        "directors": group_summary(movies, tables["movie_directors"], "person_id"),
        "actors": group_summary(movies, tables["movie_cast"], "person_id"),
        "languages": language_summary(movies),
    }
    for metric in ["weighted_score", "vote_average", "revenue", "popularity"]:
        aggregates[f"top10_{metric}"] = top_movies(movies, prior, metric, config["minimum_votes"], smoothing=config["smoothing"])
    destination = ROOT / "reports" / "tables"
    destination.mkdir(parents=True, exist_ok=True)
    for name, frame in aggregates.items():
        if name.startswith("top10"):
            frame = frame[["id", "title", "release_year", "vote_average", "vote_count", "weighted_score", "revenue", "popularity"]]
        frame.to_csv(destination / f"{name}.csv", index=False, encoding="utf-8-sig")
    numeric = movies[["vote_average", "runtime_clean", "budget_clean", "revenue", "popularity", "vote_count"]].copy()
    numeric["vote_average"] = numeric.vote_average.where(movies.has_score)
    numeric["revenue"] = numeric.revenue.where(numeric.revenue.gt(0))
    numeric.describe().T.to_csv(destination / "numeric_summary.csv", encoding="utf-8-sig")
    weighted_top = aggregates["top10_weighted_score"]
    group_summary(weighted_top, tables["movie_genres"], "genre_id", "label").to_csv(destination / "top10_genres.csv", index=False, encoding="utf-8-sig")
    period_summary(weighted_top, "decade").to_csv(destination / "top10_decades.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame([{"scope": name, "movies": len(frame), "runtime_median": frame.runtime_clean.median(),
                   "positive_budget_median": frame.budget_clean.median()}
                  for name, frame in [("weighted_top10", weighted_top), ("all_released", movies)]]).to_csv(destination / "top10_characteristics.csv", index=False, encoding="utf-8-sig")
    matrix = decade_genres(movies, tables["movie_genres"])
    matrix.to_csv(destination / "decade_genres.csv", encoding="utf-8-sig")
    correlation_frame(movies).corr(method="spearman").to_csv(destination / "correlation.csv", encoding="utf-8-sig")
    export_html(analysis_figures(movies, tables, prior), ROOT / "reports" / "analysis.html")
    leader = aggregates["top10_weighted_score"].iloc[0]
    busiest = aggregates["yearly"].sort_values("count", ascending=False).iloc[0]
    overview = {"data_version": manifest["data_version"], "released_movies": len(movies),
                "scored_movies": int(movies.has_score.sum()), "score_prior": prior,
                "busiest_year": int(busiest.release_year), "busiest_count": int(busiest['count']),
                "weighted_leader": str(leader.title), "weighted_leader_score": float(leader.weighted_score)}
    write_json(ROOT / "reports" / "analysis_summary.json", overview)





    report = ["# 探索性分析与榜单报告", "", f"数据版本：`{manifest['data_version']}`。完整交互图见 [analysis.html](analysis.html)，聚合明细见 [tables](tables)。", "",
              f"默认已上映范围共 {len(movies):,} 部，其中 {int(movies.has_score.sum()):,} 部有有效评分。", "",
              f"- 本数据集收录电影数量最多的年份为 {int(busiest.release_year)} 年，共 {int(busiest['count'])} 部；这不是全球发行量统计。",
              f"- 有效评分均值为 {prior:.3f}，用于固定加权榜单先验。",
              f"- 默认加权评分榜首为 {leader.title}，WR 为 {leader.weighted_score:.3f}，原始评分 {leader.vote_average:.1f}，投票数 {int(leader.vote_count):,}。", "",
              "## 图表与统计口径", "",
              "年度和年代评分线只连接有效评分样本不少于 10 部的组；其他组保留数量及均值明细并标记。类型、语言评分比较至少 20 部有效评分作品；人物评分排名至少 3 部。",
              "多类型、多演员、多导演各自计入对应组，组数量之和可以超过电影总量。国家、人物与类型分别聚合，没有进行交叉展开。", "",
              "预算、票房、热度、票数与评分的相关性仅描述样本关联；正票房相关性排除零票房，预算相关性使用已知正预算。相关性不证明因果。",
              "数据偏向英语电影，且上映日期截至 2017 年；不能将快照评分解释为同一电影的历史评分变化。", ""]
    (ROOT / "reports" / "ANALYSIS.md").write_text("\n".join(report), encoding="utf-8")
    return overview
