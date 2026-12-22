"""探索性分析的计算层：筛选、评分、聚合、相关性、Top10 与报告导出。

本文件只处理 DataFrame 和统计规则；具体绘图由 src/charts.py 完成。
这种分层让同一个统计函数既能被测试，也能被多种图表复用。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.config import load_config


def filter_movies(movies: pd.DataFrame, years: tuple[int, int] | None = None,
                  genres: list[str] | None = None, languages: list[str] | None = None,
                  minimum_votes: int = 0, released_only: bool = True,
                  include_unknown_year: bool = True) -> pd.DataFrame:
    """按上映状态、年份、类型、语言和最低票数组合筛选电影。

    参数要点：``tuple[int, int] | None`` 表示“整数二元组或 None”；None 是未传筛选条件的默认约定。
    返回新的 DataFrame 副本，不修改原表。
    高级语法：pandas 多条件必须使用逐元素运算符 ``&``、``|``，并给每个条件加括号；
    不能用 and/or，因为 and/or 无法判断整个 Series 应被当成 True 还是 False。
    """
    mask = pd.Series(True, index=movies.index)  # 先建立“全部选中”的布尔掩码。
    if released_only:
        mask &= movies.is_released  # &= 等价于 mask = mask & ...，每步进一步缩小范围。
    if years is not None:
        # *years 把 (起始年, 结束年) 解包成 between 的两个位置参数。
        mask &= movies.release_year.between(*years) | (movies.release_year.isna() & include_unknown_year)
    if genres:
        selected = set(genres)
        # map 对每部电影的类型列表执行 lambda；集合 intersection 判断是否有共同类型。
        mask &= movies.genre_names.map(lambda values: bool(selected.intersection(values)))
    if languages:
        mask &= movies.original_language.isin(languages)
    mask &= movies.vote_count.ge(minimum_votes)
    return movies.loc[mask].copy()


def scored(movies: pd.DataFrame) -> pd.DataFrame:
    """只保留 has_score=True 的电影，即票数>0 且评分在 (0, 10] 的记录。"""
    return movies.loc[movies.has_score].copy()


def score_prior(all_movies: pd.DataFrame) -> float:
    """计算加权评分所需的全局先验均值 C。

    使用全部已上映且评分有效的电影，而不是当前筛选子集，保证筛选前后的评分基准稳定。
    如果没有可用样本则主动报错，避免返回没有意义的空均值。
    """
    values = all_movies.loc[all_movies.is_released & all_movies.has_score, "vote_average"]
    if values.empty:
        raise ValueError("没有可计算榜单评分基准的电影。")
    return float(values.mean())


def add_weighted_score(movies: pd.DataFrame, prior: float, smoothing: float = 50) -> pd.DataFrame:
    """新增贝叶斯加权评分 weighted_score。

    公式：WR = (v * R + m * C) / (v + m)。其中 v 是票数，R 是原始评分，
    m 是 smoothing，C 是 prior。票数越少，WR 越接近总体均值；票数越多，越接近影片自身评分。
    ``Series.where(has_score)`` 让无有效评分的电影保持缺失，不制造虚假榜单分数。
    """
    if smoothing <= 0 or not np.isfinite(prior):
        raise ValueError("平滑参数必须大于 0，评分先验必须为有限值。")
    result = movies.copy()
    votes = result.vote_count.clip(lower=0).fillna(0)  # 票数异常负值截为0，缺失也按0处理。
    result["weighted_score"] = ((votes * result.vote_average + smoothing * prior) / (votes + smoothing)).where(result.has_score)
    return result


def top_movies(movies: pd.DataFrame, prior: float, metric: str = "weighted_score",
               minimum_votes: int | None = None, k: int = 10, smoothing: float | None = None) -> pd.DataFrame:
    """生成加权评分、原始评分、正票房或热度 Top k 榜单。

    minimum_votes、smoothing 为 None 时读取 config.yaml；显式传值则优先使用传入值。
    排序规则：目标指标降序 -> 票数降序 -> 电影 ID 升序。最后一级让并列结果保持确定顺序。
    """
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
    # ascending 列表与排序列一一对应；head(k) 取前 k 行。
    return result.sort_values([metric, "vote_count", "id"], ascending=[False, False, True]).head(k).copy()


def period_summary(movies: pd.DataFrame, period: str = "release_year", minimum: int | None = None) -> pd.DataFrame:
    """按年份或年代统计电影数、有效评分数、均值、中位数和趋势可用评分。

    小样本组仍保留数量与均值明细，但 trend_score 置空，避免折线图把偶然波动画成趋势。
    ``DataFrame.attrs`` 用于附加门槛和分析范围等元数据，不会成为普通数据列。
    """
    minimum = load_config()["analysis"]["period_minimum"] if minimum is None else minimum
    valid = movies.dropna(subset=[period])
    # nunique 按电影 ID 去重，防止关系数据导致同一电影被重复计数。
    count = valid.groupby(period).id.nunique().rename("count")
    # 命名聚合：score_count="size" 等写法直接指定输出列名和聚合函数。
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
    """通用的多对一分组统计，供类型、导演、演员和语言复用。

    relations 是“电影—分组对象”关系表，key 如 genre_id/person_id，label 是显示名称列。
    ``validate="many_to_one"`` 表示一部电影可对应多个分组，但每个电影 ID 在主表只能出现一次。
    返回 count、score_count、mean_score、median_score、name 等列。
    """
    relation = relations.drop_duplicates(["movie_id", key])
    joined = relation.merge(movies[["id", "vote_average", "has_score"]], left_on="movie_id", right_on="id", validate="many_to_one")
    counts = joined.groupby(key).movie_id.nunique().rename("count")
    scores = joined.loc[joined.has_score].groupby(key).vote_average.agg(score_count="size", mean_score="mean", median_score="median")
    labels = relation.drop_duplicates(key).set_index(key)[label].rename("name")
    # 三个 Series/DataFrame 以分组 key 为索引连接，最后 reset_index 还原为普通列。
    result = counts.to_frame().join(scores).join(labels).reset_index().rename(columns={key: "group_id"})
    result["score_count"] = result.score_count.fillna(0).astype(int)
    return result.sort_values(["count", "group_id"], ascending=[False, True])


def language_summary(movies: pd.DataFrame) -> pd.DataFrame:
    """把主表的语言字段临时整理成关系表结构，再复用 group_summary。"""
    relations = movies[["id", "original_language"]].rename(columns={"id": "movie_id", "original_language": "language"})
    relations["name"] = relations.language
    return group_summary(movies, relations, "language")


def decade_genres(movies: pd.DataFrame, genres: pd.DataFrame, proportion: bool = False) -> pd.DataFrame:
    """生成“年代 × 类型”的电影数量矩阵；proportion=True 时改为百分比。

    pivot_table 将关系明细透视为宽表：行是类型，列是年代，值是去重电影数。
    百分比分母是该年代全部入选电影（包括无类型电影），不是各类型数量之和；
    因一部电影可属于多个类型，各类型占比相加可能超过100%。
    """
    joined = genres.drop_duplicates(["movie_id", "genre_id"]).merge(movies[["id", "decade"]].dropna(),
                                                                  left_on="movie_id", right_on="id", validate="many_to_one")
    result = joined.pivot_table(index="label", columns="decade", values="movie_id", aggfunc="nunique", fill_value=0)
    result.columns = result.columns.astype(int)
    if proportion:
        denominator = movies.dropna(subset=["decade"]).groupby("decade").id.nunique()
        # div(..., axis=1) 按列标签对齐年代，而不是单纯按位置相除。
        result = result.div(denominator, axis=1) * 100
    return result.sort_index(axis=1)


def correlation_frame(movies: pd.DataFrame) -> pd.DataFrame:
    """构造用于 Spearman 相关分析的数值表。

    对预算、票房、热度和票数使用 log1p 压缩极端长尾，减少超大数值对视觉和单调关系的支配。
    零票房先转成缺失；片长/预算使用清洗后的正值字段。相关性只表示样本关联，不代表因果。
    """
    frame = scored(movies)
    return pd.DataFrame({"评分": frame.vote_average, "预算（对数）": np.log1p(frame.budget_clean),
                         "片长": frame.runtime_clean, "上映年": frame.release_year,
                         "正票房（对数）": np.log1p(frame.revenue.where(frame.revenue.gt(0))),
                         "热度（对数）": np.log1p(frame.popularity.clip(lower=0)),
                         "票数（对数）": np.log1p(frame.vote_count)})


def export_analysis(tables: dict, manifest: dict) -> dict:
    """执行全部 EDA 导出，返回分析摘要 overview 字典。

    输入 tables 是 load_tables 返回的五表字典，manifest 提供数据版本。
    输出包括 reports/tables 下16份CSV、analysis.html、analysis_summary.json 和 ANALYSIS.md。
    函数在内部导入 charts 是“局部导入”：避免 analysis 与 charts 因相互调用而在模块加载时循环导入。
    """
    from src.charts import analysis_figures, export_html
    from src.config import ROOT, write_json

    config = load_config()["analysis"]
    movies = filter_movies(tables["movies"])  # 默认只分析已上映电影。
    prior = score_prior(tables["movies"])

    # 各类基础聚合集中放进字典，后面可用统一循环导出，减少重复代码。
    aggregates = {
        "yearly": period_summary(movies), "decades": period_summary(movies, "decade"),
        "genres": group_summary(movies, tables["movie_genres"], "genre_id", "label"),
        "directors": group_summary(movies, tables["movie_directors"], "person_id"),
        "actors": group_summary(movies, tables["movie_cast"], "person_id"),
        "languages": language_summary(movies),
    }
    for metric in ["weighted_score", "vote_average", "revenue", "popularity"]:
        # f-string 动态生成 top10_weighted_score 等字典键。
        aggregates[f"top10_{metric}"] = top_movies(movies, prior, metric, config["minimum_votes"], smoothing=config["smoothing"])

    destination = ROOT / "reports" / "tables"
    destination.mkdir(parents=True, exist_ok=True)
    for name, frame in aggregates.items():
        if name.startswith("top10"):
            # 榜单只导出展示和核查所需字段，不把庞大的列表字段写进CSV。
            frame = frame[["id", "title", "release_year", "vote_average", "vote_count", "weighted_score", "revenue", "popularity"]]
        # utf-8-sig 带 BOM，方便 Windows Excel 正确识别中文；index=False 不写行号。
        frame.to_csv(destination / f"{name}.csv", index=False, encoding="utf-8-sig")

    numeric = movies[["vote_average", "runtime_clean", "budget_clean", "revenue", "popularity", "vote_count"]].copy()
    numeric["vote_average"] = numeric.vote_average.where(movies.has_score)
    numeric["revenue"] = numeric.revenue.where(numeric.revenue.gt(0))
    # describe() 给出计数、均值、标准差和分位数；.T 转置为“一行一个指标”。
    numeric.describe().T.to_csv(destination / "numeric_summary.csv", encoding="utf-8-sig")

    # 进一步分析加权Top10自身的类型、年代和数值特征，并与全部已上映电影比较。
    weighted_top = aggregates["top10_weighted_score"]
    group_summary(weighted_top, tables["movie_genres"], "genre_id", "label").to_csv(destination / "top10_genres.csv", index=False, encoding="utf-8-sig")
    period_summary(weighted_top, "decade").to_csv(destination / "top10_decades.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame([{"scope": name, "movies": len(frame), "runtime_median": frame.runtime_clean.median(),
                   "positive_budget_median": frame.budget_clean.median()}
                  for name, frame in [("weighted_top10", weighted_top), ("all_released", movies)]]).to_csv(destination / "top10_characteristics.csv", index=False, encoding="utf-8-sig")

    matrix = decade_genres(movies, tables["movie_genres"])
    matrix.to_csv(destination / "decade_genres.csv", encoding="utf-8-sig")
    # Spearman 基于秩次衡量单调关系；pandas 默认对每对列使用成对有效值。
    correlation_frame(movies).corr(method="spearman").to_csv(destination / "correlation.csv", encoding="utf-8-sig")
    export_html(analysis_figures(movies, tables, prior), ROOT / "reports" / "analysis.html")

    # iloc[0] 按位置取第一行；此处前面已排序，所以分别是加权榜首和收录量最高年份。
    leader = aggregates["top10_weighted_score"].iloc[0]
    busiest = aggregates["yearly"].sort_values("count", ascending=False).iloc[0]
    overview = {"data_version": manifest["data_version"], "released_movies": len(movies),
                "scored_movies": int(movies.has_score.sum()), "score_prior": prior,
                "busiest_year": int(busiest.release_year), "busiest_count": int(busiest['count']),
                "weighted_leader": str(leader.title), "weighted_leader_score": float(leader.weighted_score)}
    write_json(ROOT / "reports" / "analysis_summary.json", overview)

    # Markdown 同样采用“逐行列表 + 一次写入”。:, 添加千位分隔，.3f 保留三位小数。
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
