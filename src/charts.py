"""探索性分析的 Plotly 图表层与离线 HTML 导出。

src/analysis.py 负责“算什么”，本文件负责“怎么画”。
每个图表函数返回 go.Figure，便于单独测试；analysis_figures 再把全部图组合成报告输入。
"""
from __future__ import annotations

import html
import textwrap
from pathlib import Path

import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go

from src.analysis import correlation_frame, decade_genres, group_summary, language_summary, period_summary, scored, top_movies
from src.config import load_config

BLUE = "#927038"
AMBER = "#347C79"
COLORS = [BLUE, AMBER, "#575C7D", "#AC6550", "#5E7885", "#8B7588"]
LABELS = {"count": "电影数量", "mean_score": "平均评分", "vote_average": "原始评分",
          "weighted_score": "加权评分 WR", "revenue": "票房原始数值", "popularity": "热度"}


def style(fig: go.Figure, title: str = "", height: int = 360) -> go.Figure:
    """统一设置图表主题、字体、边距、网格线和背景，返回同一个 Figure。

    ``dict(...)`` 与字典字面量 {} 等价；Plotly 用嵌套字典描述布局和样式。
    ``50 if title else 20`` 是条件表达式：有标题时给顶部更多空间。
    """
    fig.update_layout(template="plotly_white", title=dict(text=title, font_size=17), height=height,
                      margin=dict(l=12, r=20, t=50 if title else 20, b=24),
                      font=dict(family="Segoe UI, Microsoft YaHei, sans-serif", size=12, color="#3E4852"),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      colorway=COLORS, legend_title_text="", hoverlabel=dict(font_size=13))
    fig.update_xaxes(gridcolor="#EEECE6", zeroline=False)
    fig.update_yaxes(gridcolor="#EEECE6", zeroline=False)
    return fig


def bar_figure(frame: pd.DataFrame, metric: str = "count", label: str = "name", title: str = "",
               limit: int = 20, color: str = BLUE) -> go.Figure:
    """把聚合表画成横向条形图，可复用于作品数、评分和 Top10。

    metric 是排序和数值列，label 是名称列；重复名称追加 ID，避免误以为两条记录相同。
    kind="stable" 使用稳定排序，指标相同时尽量保留原顺序。
    """
    values = frame.dropna(subset=[metric]).sort_values(metric, ascending=False, kind="stable").head(limit).copy()
    values["display"] = values[label].astype(str)
    if values["display"].duplicated().any():
        key = "group_id" if "group_id" in values else "id"
        values["display"] += " · " + values[key].astype(str)
    # map + lambda 逐条缩短长名称，placeholder 指定省略号。
    values["display"] = values["display"].map(lambda value: textwrap.shorten(value, width=42, placeholder="…"))
    # 字典推导式只把实际存在且不是当前指标的列加入悬浮提示。
    hover = {key: True for key in ["count", "score_count", "vote_count", "release_year"] if key in values and key != metric}
    hover[label] = True
    # iloc[::-1] 反转行顺序，使最大值最终显示在横向图的最上方。
    fig = px.bar(values.iloc[::-1], x=metric, y="display", orientation="h", text_auto=".2f" if "score" in metric or metric == "vote_average" else ".3s",
                 hover_data=hover, labels={metric: LABELS.get(metric, metric), "display": ""})
    fig.update_traces(marker_color=color, textposition="outside", cliponaxis=False)
    if "score" in metric or metric == "vote_average":
        fig.update_xaxes(range=[0, 10])
    # 图高随条目数增加，但用 min/max 限制在330到680像素之间。
    return style(fig, title, max(330, min(680, len(values) * 26 + 90)))


def yearly_figure(summary: pd.DataFrame, scores: bool = False, period: str = "release_year") -> go.Figure:
    """绘制年度/年代电影数量，或均值与中位数评分折线。

    summary 来自 period_summary；函数从 attrs 读取小样本门槛。
    scores=True 时预先屏蔽小样本组，connectgaps=False 不把无效区间强行连线。
    """
    minimum = summary.attrs.get("minimum", load_config()["analysis"]["period_minimum"])
    if scores:
        fig = go.Figure()
        for field, label, color in [("trend_score", f"均值（每组至少 {minimum} 部）", BLUE), ("median_score", f"中位数（每组至少 {minimum} 部）", AMBER)]:
            values = summary[field].where(~summary.small_sample)
            # customdata 把额外样本数附到每个点，供 hovertemplate 的 %{customdata[0]} 使用。
            fig.add_scatter(x=summary[period], y=values, name=label, mode="lines+markers", connectgaps=False,
                            line=dict(color=color, width=2), customdata=summary[["score_count"]].values,
                            hovertemplate="年份 %{x}<br>评分 %{y:.2f}<br>有效评分影片 %{customdata[0]}<extra>%{fullData.name}</extra>")
        fig.update_yaxes(title="快照评分", range=[0, 10])
        title = "不同年代电影的评分" if period == "decade" else "不同上映年份电影的评分"
    else:
        fig = px.bar(summary, x=period, y="count", labels={period: "上映年份" if period == "release_year" else "年代", "count": "收录电影数"})
        fig.update_traces(marker_color=BLUE)
        title = "各年代电影数量" if period == "decade" else "电影收录量"
    return style(fig, title)


def histogram(movies: pd.DataFrame, field: str = "vote_average") -> go.Figure:
    """绘制评分或片长的30箱直方图。

    np.histogram 返回 counts（每箱数量）和 edges（31个边界）。
    代码先在 Python/NumPy 端聚合，只把30根柱子发送给浏览器，避免嵌入几千条原始电影数据。
    """
    valid = scored(movies) if field == "vote_average" else movies.loc[movies.runtime_clean.notna()]
    counts, edges = np.histogram(valid[field].dropna().to_numpy(), bins=30)
    # edges[:-1] 是各箱左边界，edges[1:] 是右边界；二者均值作为柱子的x坐标。
    fig = go.Figure(go.Bar(x=(edges[:-1] + edges[1:]) / 2, y=counts,
                          width=np.diff(edges), customdata=np.column_stack([edges[:-1], edges[1:]]),
                          hovertemplate="区间 %{customdata[0]:.2f}–%{customdata[1]:.2f}<br>电影 %{y} 部<extra></extra>"))
    fig.update_xaxes(title="有效评分" if field == "vote_average" else "已知片长（分钟）")
    fig.update_traces(marker_color=BLUE, marker_line_color="white", marker_line_width=1)
    fig.update_yaxes(title="电影数量")
    return style(fig, "评分分布" if field == "vote_average" else "片长分布")


def heatmap_figure(matrix: pd.DataFrame, title: str, percent: bool = False, correlation: bool = False) -> go.Figure:
    """绘制相关性或年代×类型热力图。

    correlation=True 时颜色范围固定为[-1,1]，并显示两位小数；
    percent=True 时上限为100。嵌套条件表达式让三种模式的配置保持在一处。
    """
    fig = px.imshow(matrix, aspect="auto", color_continuous_scale="BrBG" if correlation else ["#F6F3EB", "#D8BE8C", "#927038", "#443520"],
                    zmin=-1 if correlation else 0, zmax=1 if correlation else (100 if percent else None),
                    labels={"color": "相关系数" if correlation else ("占比 %" if percent else "电影数")},
                    text_auto=".2f" if correlation else False)
    return style(fig, title, 480)


def group_boxplot(movies: pd.DataFrame, relations: pd.DataFrame | None = None) -> go.Figure:
    """比较类型或语言的评分箱线分布，只保留达到样本量门槛的组。

    relations=None 时按原始语言比较；传入电影类型关系表时按类型比较。
    箱线图展示中位数、四分位数和须的范围，比只比较均值更能看出离散程度。
    """
    minimum = load_config()["analysis"]["comparison_minimum"]
    rated = scored(movies)
    if relations is not None:
        joined = relations.drop_duplicates(["movie_id", "genre_id"]).merge(rated[["id", "vote_average"]], left_on="movie_id", right_on="id")
        enough = joined.groupby("label").movie_id.nunique()
        # enough[enough >= minimum].index 得到达标类型名，再用 isin 过滤明细。
        joined = joined.loc[joined.label.isin(enough[enough >= minimum].index)]
        label, axis = "label", "类型"
    else:
        counts = rated.original_language.value_counts()
        joined = rated.loc[rated.original_language.isin(counts[counts >= minimum].index)]
        label, axis = "original_language", "原始语言"

    fig = go.Figure()
    for name, group in joined.groupby(label, sort=False):
        values = group.vote_average.to_numpy()
        # 一次算出Q1、中位数、Q3并解包；IQR=Q3-Q1 表示中间50%数据的跨度。
        q1, median, q3 = np.quantile(values, [.25, .5, .75], method="linear")
        iqr = q3 - q1
        # Tukey 1.5*IQR 规则确定须边界；inside 是落在边界内的真实评分。
        inside = values[(values >= q1 - 1.5 * iqr) & (values <= q3 + 1.5 * iqr)]
        # 直接传预计算统计量，boxpoints=False 不重复传输每部电影的评分向量。
        fig.add_trace(go.Box(name=str(name), x=[str(name)], orientation="v", q1=[q1], median=[median], q3=[q3],
                             lowerfence=[inside.min()], upperfence=[inside.max()],
                             boxpoints=False, marker_color=BLUE, showlegend=False))
    fig.update_xaxes(title=axis, type="category")
    fig.update_yaxes(title="评分", range=[0, 10])
    return style(fig, "评分分布比较", 410)


def analysis_figures(movies: pd.DataFrame, tables: dict, prior: float) -> list[tuple[str, go.Figure, str]]:
    """生成报告中的16张图，返回 ``(标题, Figure, 图下注释)`` 三元组列表。

    返回类型中的 list[tuple[...]] 精确描述嵌套结构，有助于 IDE 自动补全和静态检查。
    本函数负责选择统计结果与图形类型，不在此写HTML。
    """
    settings = load_config()["analysis"]
    yearly = period_summary(movies)
    genres = group_summary(movies, tables["movie_genres"], "genre_id", "label")
    directors = group_summary(movies, tables["movie_directors"], "person_id")
    actors = group_summary(movies, tables["movie_cast"], "person_id")
    languages = language_summary(movies)
    top = top_movies(movies, prior)
    figures = [
        ("年度收录量", yearly_figure(yearly), "收录量仅指当前数据集，不代表全球发行总量。"),
        ("年度评分", yearly_figure(yearly, True), "按上映年比较同一数据快照的评分；不足 10 部的组在线图中留空。"),
        ("评分分布", histogram(movies), "仅纳入有投票且评分大于 0 的影片。"),
        ("片长分布", histogram(movies, "runtime_clean"), "排除空值与非正片长。"),
        ("加权评分 Top10", bar_figure(top, "weighted_score", "title", "加权评分 Top10"), "最低 50 票，固定全量先验与平滑参数 50。"),
        ("类型数量", bar_figure(genres, title="类型数量"), "同一电影可以计入多个类型组。"),
        ("类型评分", bar_figure(genres.loc[genres.score_count.ge(settings["comparison_minimum"])], "mean_score", title="类型平均评分"), f"每组至少 {settings['comparison_minimum']} 部有效评分电影。"),
        ("类型评分分布", group_boxplot(movies, tables["movie_genres"]), "同时比较分布，均值不代表每部电影的表现。"),
        ("语言评分", bar_figure(languages.loc[languages.score_count.ge(settings["comparison_minimum"])], "mean_score", title="原始语言评分对比"), f"按原始语言分组，每组至少 {settings['comparison_minimum']} 部有效评分电影。"),
        ("导演作品数", bar_figure(directors, title="导演作品数量 Top20"), "按人物 ID 聚合，作品数按电影 ID 去重。"),
        ("导演评分", bar_figure(directors.loc[directors.score_count.ge(settings["person_minimum"])], "mean_score", title="导演平均评分"), f"至少 {settings['person_minimum']} 部有效评分作品；样本内关联不代表因果。"),
        ("演员作品数", bar_figure(actors, title="演员作品数量 Top20"), "统计全部有效出演，包含配角；同人多角色只计一部。"),
        ("演员评分", bar_figure(actors.loc[actors.score_count.ge(settings["person_minimum"])], "mean_score", title="演员平均评分"), f"至少 {settings['person_minimum']} 部有效评分作品。"),
        ("年代构成", yearly_figure(period_summary(movies, "decade"), period="decade"), "年代按年份向下取整到十位。"),
        ("年代与类型", heatmap_figure(decade_genres(movies, tables["movie_genres"]), "年代 × 类型电影数量"), "数量矩阵，多标签分别计数。"),
        ("数值相关性", heatmap_figure(correlation_frame(movies).corr(method="spearman"), "Spearman 相关性", correlation=True), "采用成对有效值；不同单元格样本量可能不同，相关不等于因果。"),
    ]
    return figures


def export_html(figures: list[tuple[str, go.Figure, str]], path: Path) -> None:
    """把 Figure 列表拼成可离线打开的单文件 HTML。

    Plotly JavaScript 只嵌入第一张图，其余图复用，避免重复嵌入造成文件无谓增大。
    html.escape 转义标题和注释中的 HTML 特殊字符，防止文本被当成标签执行。
    """
    sections = []
    for i, (title, figure, caption) in enumerate(figures):
        # enumerate 同时提供序号和解包后的三元组；div_id 保证每张图在页面中唯一。
        chart = figure.to_html(full_html=False, include_plotlyjs=i == 0, config={"displaylogo": False, "responsive": True}, div_id=f"chart-{i}")
        sections.append(f"<section><h2>{html.escape(title)}</h2><p>{html.escape(caption)}</p>{chart}</section>")
    document = '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>MovieScope 分析报告</title><style>body{font:16px/1.65 "Segoe UI","Microsoft YaHei",sans-serif;background:#f8fafc;color:#172b4d;margin:0 auto;padding:32px;max-width:1150px}section{background:white;border:1px solid #dbe4ee;border-radius:12px;padding:24px;margin:24px 0}h1{color:#1e40af}p{color:#475569} @media(max-width:600px){body{padding:12px}section{padding:12px}}</style><h1>MovieScope · 电影数据分析</h1><p>TMDB 本地历史数据快照 · 可离线交互 · 图表支持缩放、悬浮与图片导出</p>' + "".join(sections) + '</html>'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(document, encoding="utf-8")
