"""Chinese Streamlit pages. All statistics come from the shared analysis services."""
from __future__ import annotations

import html

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from src.analysis import (correlation_frame, decade_genres, filter_movies, group_summary,
                          language_summary, period_summary, score_prior, scored, top_movies)
from src.charts import (AMBER, BLUE, bar_figure, group_boxplot, heatmap_figure,
                        histogram, style, yearly_figure)
from src.config import ROOT, load_config, read_json
from src.data import GENRE_LABELS, LANGUAGE_LABELS
from src.services import (load_rating_model, load_recommendation_index, load_verified_data,
                          prediction_frame, workspace_fingerprint)

PAGES = {"数据概览": "overview", "趋势与评分": "trends", "Top10 榜单": "ranking",
         "类型与人物": "profiles", "电影推荐": "recommend", "评分预测": "predict"}
TABLE_LABELS = {"id": "电影 ID", "title": "电影名称", "release_year": "上映年", "vote_average": "原始评分",
                "vote_count": "投票数", "weighted_score": "加权评分", "revenue": "票房原始数值", "popularity": "热度",
                "name": "名称", "count": "电影数", "score_count": "有效评分作品数", "mean_score": "平均评分",
                "median_score": "评分中位数", "group_id": "分组 ID", "similarity": "内容相似度", "reason": "推荐理由",
                "runtime_clean": "片长（分钟）", "decade": "年代", "step": "处理阶段", "remaining": "电影数"}


@st.cache_resource(show_spinner="加载中 · 正在校验电影数据…", max_entries=2)
def cached_data(fingerprint):
    # Shared read-only tables. Page filters and analysis services return copies.
    # The fingerprint still invalidates the cache after any source/artifact change.
    return load_verified_data()


@st.cache_resource(show_spinner=False, max_entries=2)
def cached_catalog(fingerprint):
    tables, _, _ = cached_data(fingerprint)
    movies = tables["movies"]
    lookup = movies.set_index("id", drop=False)
    lookup.attrs["labels"] = {
        int(row.id): f"{row.title} · {int(row.release_year) if pd.notna(row.release_year) else '年份未知'}"
        for row in movies.itertuples(index=False)
    }
    labels = lookup.attrs["labels"]
    duplicates = pd.Series(labels).duplicated(keep=False)
    for mid in duplicates[duplicates].index:
        labels[mid] += f" · #{mid}"
    return {"lookup": lookup, "ids": movies.sort_values("title").id.tolist(),
            "genres": sorted({name for names in movies.genre_names for name in names}),
            "languages": movies.original_language.value_counts().index.tolist(),
            "genre_names": tables["movie_genres"].drop_duplicates("genre_id").set_index("genre_id").label.to_dict(),
            "countries": tables["movie_countries"].drop_duplicates("code").set_index("code")["name"].to_dict(),
            "directors": tables["movie_directors"].drop_duplicates("person_id").set_index("person_id")["name"].to_dict(),
            "actors": tables["movie_cast"].drop_duplicates("person_id").set_index("person_id")["name"].to_dict()}


@st.cache_data(show_spinner="加载中 · 正在寻找相似电影…", max_entries=24)
def cached_recommendations(fingerprint, candidate_ids, seeds, k, mode):
    from src.recommendation import recommend

    tables, manifest, _ = cached_data(fingerprint)
    movies = tables["movies"]
    index = cached_index(fingerprint, manifest["data_version"])
    return recommend(index, movies, movies.loc[movies.id.isin(candidate_ids)], list(seeds), k, mode)


@st.cache_resource(show_spinner="正在载入评分模型…")
def cached_model(fingerprint, data_version):
    return load_rating_model({"data_version": data_version})


@st.cache_resource(show_spinner="正在载入推荐内容索引…")
def cached_index(fingerprint, data_version):
    return load_recommendation_index({"data_version": data_version})


def plot(figure, key: str | None = None):
    st.plotly_chart(figure, width="stretch", config={"displaylogo": False, "responsive": True}, key=key)


def table(frame: pd.DataFrame, filename: str, columns: list[str] | None = None, download: bool = True):
    output = frame[columns].copy() if columns else frame.copy()
    shown = output.rename(columns=TABLE_LABELS)
    st.dataframe(shown, hide_index=True, width="stretch")
    if download:
        st.download_button("下载当前明细 CSV", shown.to_csv(index=False).encode("utf-8-sig"), filename,
                           mime="text/csv", key=f"download-{filename}")


def movie_label(mid: int, lookup: pd.DataFrame) -> str:
    return lookup.attrs["labels"][mid]


def hint(text: str, key: str):
    with st.popover("说明", icon=":material/info:", type="tertiary", key=f"hint-{key}", help="查看说明"):
        st.write(text)


def page_header(title: str, note: str, key: str):
    with st.container(key="page_header"):
        left, right = st.columns([12, 1], vertical_alignment="center")
        left.markdown(f"<h1>{html.escape(title)}</h1>", unsafe_allow_html=True)
        with right:
            hint(note, key)


def reset_filters():
    for key in ["filter_years", "filter_genres", "filter_languages"]:
        st.session_state.pop(key, None)


def filters(movies: pd.DataFrame, catalog: dict) -> pd.DataFrame:
    st.sidebar.divider()
    years = (int(movies.release_year.min()), int(movies.release_year.max()))
    year_range = st.sidebar.slider("上映年份", *years, value=years, key="filter_years")
    genres = st.sidebar.multiselect("电影类型", catalog["genres"],
                                   format_func=lambda value: GENRE_LABELS.get(value, value), key="filter_genres")
    languages = st.sidebar.multiselect("原始语言", catalog["languages"],
                                       format_func=lambda value: LANGUAGE_LABELS.get(value, value), key="filter_languages")
    result = filter_movies(movies, year_range, genres, languages)
    st.sidebar.caption(f"{len(result):,} 部电影")
    if year_range != years or genres or languages:
        st.sidebar.button("重置筛选", on_click=reset_filters, width="stretch")
    return result


def details_table(frame, filename, columns=None, label="数据明细"):
    panel = st.expander(label, key=f"detail-table-{filename}", on_change="rerun")
    if panel.open:
        with panel:
            table(frame, filename, columns)


@st.dialog("电影详情", width="medium")
def movie_dialog(mid, fingerprint):
    row = cached_catalog(fingerprint)["lookup"].loc[mid]
    st.subheader(str(row.title))
    year = str(int(row.release_year)) if pd.notna(row.release_year) else "年份未知"
    st.caption(f"{year} · {' / '.join(GENRE_LABELS.get(n, n) for n in row.genre_names)}")
    left, right = st.columns(2)
    left.metric("评分", f"{row.vote_average:.1f}" if row.has_score else "未评分")
    right.metric("片长", f"{int(row.runtime_clean)} 分钟" if pd.notna(row.runtime_clean) else "未知")
    st.write("导演：" + ("、".join(row.director_names) or "未记录"))
    st.write("演员：" + ("、".join(row.cast_names[:8]) or "未记录"))
    st.write(row.overview or "暂无简介")
    if st.button("推荐相似电影", key=f"similar-{mid}", type="primary"):
        st.session_state["next_seed_movies"] = [int(mid)]
        st.rerun(scope="app")


def overview_page(movies, tables, quality, **kwargs):
    page_header("数据概览", "TMDB 本地历史快照。默认只分析已上映电影；评分统计排除零分和无投票记录。左侧筛选作用于分析、榜单和推荐，预处理核查始终使用两份原始文件的全量数据。", "overview")
    tabs = st.tabs(["探索分析", "数据预处理"], key="overview_tab", on_change="rerun")
    if tabs[0].open:
        with tabs[0]:
            rated = scored(movies)
            with st.container(key="headline_metrics"):
                cols = st.columns(4)
                cols[0].metric("电影数", f"{len(movies):,}")
                cols[1].metric("平均评分", f"{rated.vote_average.mean():.2f}" if len(rated) else "—")
                cols[2].metric("有效评分", f"{len(rated):,}")
                cols[3].metric("年份范围", f"{int(movies.release_year.min())}–{int(movies.release_year.max())}" if movies.release_year.notna().any() else "未知")
    if tabs[0].open and movies.empty:
        with tabs[0]:
            st.info("筛选结果为空，请重置筛选。")
    elif tabs[0].open:
        with tabs[0]:
            left, right = st.columns(2)
            with left:
                plot(histogram(movies))
            with right:
                plot(histogram(movies, "runtime_clean"))
            correlation = st.expander("数值相关性", key="correlation_panel", on_change="rerun")
            if correlation.open:
                with correlation:
                    hint("Spearman 相关性使用成对有效值；预算及票房只使用已知正值。相关性不代表因果。", "correlation")
                    plot(heatmap_figure(correlation_frame(movies).corr(method="spearman"), "数值变量相关性", correlation=True))
            details_table(movies, "movies_filtered.csv", ["id", "title", "release_year", "vote_average", "vote_count", "runtime_clean"])
    if tabs[1].open:
        with tabs[1]:
            st.markdown('<div class="process-flow"><span>原始数据</span><b>→</b><span>JSON 解析</span><b>→</b><span>ID 关联</span><b>→</b><span>清洗与缺失标记</span></div>', unsafe_allow_html=True)
            cols = st.columns(4)
            cols[0].metric("原始电影", f"{quality['rows']:,}")
            cols[1].metric("ID 匹配率", "100%")
            cols[2].metric("未记录导演", f"{quality['missing_directors']}")
            cols[3].metric("演员名单为空", f"{quality['empty_cast']}")
            left, right = st.columns(2)
            with left:
                missing = pd.DataFrame([{"name": {"homepage": "官网", "tagline": "宣传语", "overview": "简介", "runtime": "片长", "release_date": "上映日期"}.get(name, name), "count": count} for name, count in quality["missing_cells"].items() if count])
                plot(bar_figure(missing, title="原始字段缺失"))
            with right:
                flow = pd.DataFrame(quality["sample_flow"])
                st.subheader("样本处理结果")
                st.dataframe(flow.rename(columns=TABLE_LABELS), hide_index=True, width="stretch")
                hint(f"导演来自 crew 中 job=Director 的记录，演员来自 cast。保留多导演与人物 ID；同人多角色去重。缺失名单不删除电影。预算为零 {quality['zero_counts']['budget']} 条、票房为零 {quality['zero_counts']['revenue']} 条，与空值分别记录；预算和片长非正值标记未知，训练阶段拟合填补。", "preprocess")
                st.download_button("下载质量报告", (ROOT / "reports" / "DATA_QUALITY.md").read_bytes(), "DATA_QUALITY.md", mime="text/markdown")


def trends_page(movies, tables, **kwargs):
    settings = load_config()["analysis"]
    minimum = settings["comparison_minimum"]
    page_header("趋势与评分", f"发行量指数据集收录量。评分线比较不同上映年份电影的历史快照，不表示同一电影评分随时间变化；每年至少 {settings['period_minimum']} 部有效评分电影才绘制评分线。类型及语言比较至少 {minimum} 部；箱线图采用线性插值四分位数，须线为 1.5 倍四分位距内的观测边界，不显示离群点。", "trends")
    tabs = st.tabs(["年度趋势", "评分对比"], key="trend_tab", on_change="rerun")
    if tabs[0].open:
        with tabs[0]:
            summary = period_summary(movies)
            left, right = st.columns(2)
            with left:
                plot(yearly_figure(summary))
            with right:
                plot(yearly_figure(summary, True))
            details_table(summary, "yearly_filtered.csv")
    if tabs[1].open:
        with tabs[1]:
            dimension = st.radio("比较维度", ["电影类型", "原始语言"], horizontal=True, key="comparison_dimension")
            if dimension == "电影类型":
                groups = group_summary(movies, tables["movie_genres"], "genre_id", "label")
                box = group_boxplot(movies, tables["movie_genres"])
            else:
                groups = language_summary(movies)
                groups["name"] = groups["name"].map(lambda code: LANGUAGE_LABELS.get(code, code))
                box = group_boxplot(movies)
            left, right = st.columns(2)
            with left:
                plot(bar_figure(groups.loc[groups.score_count.ge(minimum)], "mean_score", title="平均评分"))
            with right:
                plot(box)
            details_table(groups, "rating_comparison_filtered.csv")


def ranking_page(movies, tables, **kwargs):
    settings = load_config()["analysis"]
    prior = score_prior(tables["movies"])
    page_header("Top10 榜单", f"默认评分榜至少 {settings['minimum_votes']} 票。加权评分 WR=(vR+mC)/(v+m)，C={prior:.3f}、m={settings['smoothing']}，不随筛选改变；并列按票数降序、电影 ID 升序。票房采用原始数值。榜单画像只描述最多 10 部入榜电影。", "ranking")
    options = {"加权评分": "weighted_score", "原始评分": "vote_average", "票房": "revenue", "热度": "popularity"}
    metric_name = st.selectbox("榜单指标", list(options), key="ranking_metric")
    ranking = top_movies(movies, prior, options[metric_name], settings["minimum_votes"], smoothing=settings["smoothing"])
    if ranking.empty:
        st.info("当前没有符合榜单要求的电影，请放宽筛选。")
        return
    tabs = st.tabs(["电影榜单", "榜单画像"], key="ranking_tab", on_change="rerun")
    if tabs[0].open:
        with tabs[0]:
            plot(bar_figure(ranking, options[metric_name], "title", f"{metric_name} Top{len(ranking)}", limit=10))
            details_table(ranking, "top10_filtered.csv", ["id", "title", "release_year", "vote_average", "vote_count", "weighted_score", "revenue", "popularity"], "榜单明细")
    if tabs[1].open:
        with tabs[1]:
            left, right = st.columns(2)
            with left:
                plot(bar_figure(group_summary(ranking, tables["movie_genres"], "genre_id", "label"), title="入榜类型", limit=10))
            with right:
                plot(yearly_figure(period_summary(ranking, "decade"), period="decade"))
            st.dataframe(pd.DataFrame([{"范围": name, "电影数": len(frame), "片长中位数": frame.runtime_clean.median(), "已知正预算中位数": frame.budget_clean.median()} for name, frame in [("Top10", ranking), ("当前全部", movies)]]), hide_index=True, width="stretch")


def profiles_page(movies, tables, **kwargs):
    settings = load_config()["analysis"]
    page_header("类型与人物", "类型与人物分别按电影 ID 去重聚合；一部电影可属于多个类型或人物分组。人物按 ID 区分，演员使用全部出演名单。缺少人物名单的电影保留在主表。年代统计排除年份未知电影；评分线要求至少 10 部有效作品。类型占比以该年代全部筛选电影为分母，合计可超过 100%。", "profiles")
    dimension = st.radio("分析维度", ["电影类型", "导演", "演员", "年代"], horizontal=True, key="profile_dimension")
    if dimension == "年代":
        summary = period_summary(movies, "decade")
        left, right = st.columns(2)
        with left:
            metric = st.radio("年代指标", ["电影数量", "平均评分"], horizontal=True, key="decade_metric")
            plot(yearly_figure(summary, metric == "平均评分", "decade"))
        with right:
            percent = st.toggle("按类型占比", value=True, key="decade_percent")
            plot(heatmap_figure(decade_genres(movies, tables["movie_genres"], percent), "年代 × 类型", percent))
        details_table(summary, "decades_filtered.csv")
        return
    relation_name, key = {"电影类型": ("movie_genres", "genre_id"), "导演": ("movie_directors", "person_id"), "演员": ("movie_cast", "person_id")}[dimension]
    relation = tables[relation_name]
    summary = group_summary(movies, relation, key, "label" if dimension == "电影类型" else "name")
    if summary.empty:
        st.info("当前没有这一维度的记录。")
        return
    left, right = st.columns(2)
    ranking_by = left.radio("排序", ["作品数量", "平均评分"], horizontal=True, key="profile_sort")
    minimum = settings["comparison_minimum"] if dimension == "电影类型" else settings["person_minimum"]
    if ranking_by == "平均评分":
        minimum = right.number_input("最低有效作品数", min_value=1, max_value=500, value=minimum, key=f"profile_min_{dimension}")
    selected = summary if ranking_by == "作品数量" else summary.loc[summary.score_count.ge(minimum)]
    query = ""
    if dimension in {"导演", "演员"}:
        query = st.text_input(f"查找{dimension}", key=f"profile_search_{dimension}", placeholder="输入姓名")
        if query.strip():
            selected = selected.loc[selected.name.str.contains(query.strip(), case=False, regex=False)]
    if selected.empty:
        st.info("没有匹配结果，请调整姓名或作品数门槛。")
        return
    metric = "count" if ranking_by == "作品数量" else "mean_score"
    plot(bar_figure(selected, metric, title=f"{dimension}{ranking_by} Top20"))
    details_table(selected.sort_values(metric, ascending=False).head(200), "profile_rank_filtered.csv", label="排名明细")
    if query.strip():
        works = movies.loc[movies.id.isin(relation.loc[relation[key].isin(selected.group_id), "movie_id"])]
        details_table(works.sort_values(["vote_count", "id"], ascending=[False, True]), "profile_works.csv", ["id", "title", "release_year", "vote_average", "vote_count"], "匹配人物的作品")


def recommendation_page(movies, tables, manifest, fingerprint, **kwargs):
    page_header("电影推荐", "选择最多 5 部电影，系统按类型、关键词、简介、导演及主要演员检索相似影片，排除输入电影并遵循左侧筛选。没有偏好时展示加权评分榜；相似度不是喜欢概率。", "recommend")
    if "next_seed_movies" in st.session_state:
        st.session_state["seed_movies"] = st.session_state.pop("next_seed_movies")
    if "seed_movies" not in st.session_state:
        st.session_state["seed_movies"] = [19995]
    with st.form("recommendation_form"):
        seeds = st.multiselect("喜欢的电影", kwargs["catalog"]["ids"], format_func=lambda value: movie_label(value, kwargs["catalog"]["lookup"]), max_selections=5, key="seed_movies")
        st.form_submit_button("开始推荐", type="primary")
    try:
        results = cached_recommendations(fingerprint, tuple(movies.id), tuple(seeds), 10, "加入人物")
    except (FileNotFoundError, ValueError) as error:
        st.error(f"推荐数据不可用：{error}")
        return
    if results.empty:
        st.info("没有推荐结果，请放宽筛选。")
        return
    st.subheader("热门推荐" if results.fallback.all() else "为你推荐")
    batch_key = (tuple(results.id), tuple(seeds))
    if st.session_state.get("recommend_batch_key") != batch_key:
        st.session_state["recommend_batch_key"] = batch_key
        st.session_state["recommend_visible"] = 4
    visible = min(st.session_state["recommend_visible"], len(results))
    rows = list(results.head(visible).itertuples(index=False))
    for start in range(0, visible, 2):
        columns = st.columns(2)
        for position in range(start, min(start + 2, visible)):
            row = rows[position]
            with columns[position % 2]:
                with st.container(border=True, key=f"movie-card-{position}"):
                    rating = f"{row.vote_average:.1f}" if row.has_score else "未评分"
                    year = str(int(row.release_year)) if pd.notna(row.release_year) else "年份未知"
                    reasons = "；".join(str(row.reason).split("；")[:2])
                    st.markdown(f'<article class="movie-card"><div class="movie-top"><span class="movie-number">{position+1:02d}</span><span>{year}</span></div><h3>{html.escape(str(row.title))}</h3><div class="movie-meta"><span class="movie-rating">{rating} <small>/ 10</small></span><span>{int(row.vote_count):,} 票</span></div><p class="movie-reason">{html.escape(reasons)}</p></article>', unsafe_allow_html=True)
                    if st.button("查看详情", key=f"movie-detail-{row.id}", width="stretch"):
                        movie_dialog(int(row.id), fingerprint)
    if visible < len(results):
        def show_more():
            st.session_state["recommend_visible"] += 4
        st.button("加载更多电影", key="recommend_more", on_click=show_more, width="stretch")
    details_table(results, "recommendations_filtered.csv", ["id", "title", "release_year", "vote_average", "vote_count", "similarity", "reason"], "推荐明细")


def prediction_page(tables, manifest, fingerprint, **kwargs):
    page_header("评分预测", "采用按上映日期划分和开发集时间验证选出的 Ridge 人物模型，估计历史样本评分。输入不包含票房、热度、票数及评分派生字段；静态快照不能证明真实新片上映前的预测能力。模型误差是测试集平均误差，不是单片置信区间。", "prediction")
    try:
        model = cached_model(fingerprint, manifest["data_version"])
    except (FileNotFoundError, ValueError) as error:
        st.error(f"评分模型不可用：{error}")
        return
    pipeline = model["pipeline"]
    summary = read_json(ROOT / "reports" / "model_summary.json")
    selected = summary["selected_metrics"]
    tabs = st.tabs(["评分估计", "影响因素", "模型评估"], key="prediction_tab", on_change="rerun")
    if tabs[0].open:
        with tabs[0]:
            catalog = kwargs["catalog"]
            with st.form("prediction_form"):
                cols = st.columns(3)
                budget = cols[0].number_input("预算（原始数值）", min_value=0.0, max_value=1e10, value=50000000.0, step=1000000.0, help="未知预算填 0。数据集资金单位未确认。")
                runtime = cols[1].number_input("片长（分钟）", min_value=0, max_value=1000, value=110, help="未知片长填 0。")
                year = cols[2].number_input("上映年份", min_value=1888, max_value=2100, value=2010)
                left, right = st.columns(2)
                genres = left.multiselect("电影类型", sorted(catalog["genre_names"]), default=[18], format_func=catalog["genre_names"].__getitem__)
                language = right.selectbox("原始语言", catalog["languages"], format_func=lambda code: LANGUAGE_LABELS.get(code, code))
                with st.expander("更多信息（可选）"):
                    left, right = st.columns(2)
                    month = left.selectbox("上映月份", list(range(1, 13)), index=5)
                    countries = right.multiselect("制片国家/地区", sorted(catalog["countries"]), default=["US"], format_func=catalog["countries"].__getitem__)
                    features = pipeline.named_steps["features"]
                    directors, actors = [], []
                    if features.people:
                        directors = left.multiselect("导演", sorted(features.directors_ & catalog["directors"].keys()), format_func=catalog["directors"].__getitem__, max_selections=5)
                        actors = right.multiselect("主要演员", sorted(features.actors_ & catalog["actors"].keys()), format_func=catalog["actors"].__getitem__, max_selections=3)
                submitted = st.form_submit_button("估计电影评分", type="primary")
            if submitted:
                try:
                    inputs = prediction_frame(budget or None, runtime or None, year, month, language, genres, countries, directors, actors)
                    raw = float(pipeline.predict(inputs)[0])
                    st.session_state["last_prediction"] = {"raw": raw, "year": year, "version": manifest["data_version"]}
                except ValueError as error:
                    st.error(str(error))
            result = st.session_state.get("last_prediction")
            if result and result["version"] == manifest["data_version"]:
                st.metric("模型估计评分", f"{np.clip(result['raw'], 0, 10):.2f} / 10")
                st.caption(f"测试集平均绝对误差 {selected['MAE']:.3f} 分")
                if not int(summary["development_start"][:4]) <= result["year"] <= int(summary["development_end"][:4]):
                    st.warning("年份超出训练范围，属于外推估计。")
    if tabs[1].open:
        with tabs[1]:
            importance = pd.read_csv(ROOT / "reports" / "feature_importance.csv")
            figure = px.bar(importance.iloc[::-1], x="mae_increase", y="feature", error_x="std", orientation="h", labels={"mae_increase": "置换后 MAE 增量", "feature": "特征组"})
            plot(style(figure, "影响评分的因素", 420))
            hint(f"在最后一个开发验证窗口中进行 {load_config()['model']['permutation_repeats']} 次分组置换，数值越大表示模型越依赖该组。误差棒为标准差，负值如实保留。变量重要性不证明因果。", "importance")
    if tabs[2].open:
        with tabs[2]:
            cols = st.columns(3)
            cols[0].metric("测试 MAE", f"{selected['MAE']:.3f}")
            cols[1].metric("测试 RMSE", f"{selected['RMSE']:.3f}")
            cols[2].metric("测试电影", f"{summary['test_rows']:,}")
            comparisons = pd.read_csv(ROOT / "reports" / "model_metrics.csv")
            st.dataframe(comparisons[["model", "cv_MAE", "MAE", "RMSE", "R2", "selected"]].rename(columns={"model": "模型", "cv_MAE": "验证 MAE", "MAE": "测试 MAE", "RMSE": "测试 RMSE", "R2": "测试 R²", "selected": "采用"}), hide_index=True, width="stretch")
            predictions = pd.read_csv(ROOT / "reports" / "model_predictions.csv")
            left, right = st.columns(2)
            with left:
                figure = px.scatter(predictions, x="vote_average", y="predicted", hover_name="title", opacity=.55, labels={"vote_average": "真实评分", "predicted": "模型估计评分"})
                figure.add_shape(type="line", x0=0, y0=0, x1=10, y1=10, line=dict(color=AMBER, dash="dash"))
                figure.update_xaxes(range=[0, 10])
                figure.update_yaxes(range=[0, 10])
                plot(style(figure, "真实评分与模型输出"))
            with right:
                plot(style(px.histogram(predictions, x="residual", nbins=30, labels={"residual": "残差"}), "测试残差分布"))
            errors_panel = st.expander("分类误差", key="model_errors", on_change="rerun")
            if errors_panel.open:
                with errors_panel:
                    errors = pd.read_csv(ROOT / "reports" / "model_errors_by_genre.csv").rename(columns={"genre_names": "name", "MAE": "平均绝对误差"})
                    plot(bar_figure(errors.loc[errors['count'].ge(20)], "平均绝对误差", title="类型测试误差"))
            details_table(predictions, "model_test_predictions.csv")


def main():
    css = (ROOT / "src" / "assets" / "style.css").read_text(encoding="utf-8")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)
    st.sidebar.markdown('<div class="brand"><span class="brand-mark" aria-hidden="true"><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 4v16M17 4v16M3 9h4M3 15h4M17 9h4M17 15h4"/></svg></span><span class="brand-name">MovieScope</span></div>', unsafe_allow_html=True)
    query_page = st.query_params.get("page", "overview")
    if st.session_state.get("navigation") not in {None, *PAGES}:
        st.session_state.pop("navigation")
    initial = next((name for name, slug in PAGES.items() if slug == query_page), "数据概览")
    page = st.sidebar.radio("页面", list(PAGES), index=list(PAGES).index(initial), key="navigation", label_visibility="collapsed")
    st.query_params["page"] = PAGES[page]
    try:
        fingerprint = workspace_fingerprint()
        tables, manifest, quality = cached_data(fingerprint)
        catalog = cached_catalog(fingerprint)
    except (FileNotFoundError, ValueError) as error:
        st.error(f"数据尚未就绪：{error}")
        st.code("python scripts/build_all.py")
        st.stop()
    movies = tables["movies"]
    # Preprocessing uses the complete source even when analysis filters are empty.
    if page != "评分预测":
        movies = filters(movies, catalog)
        if movies.empty and page != "数据概览":
            page_header(page, "可调整左侧筛选条件。", "empty")
            st.info("筛选结果为空，请重置筛选。")
            return
    render = {"数据概览": overview_page, "趋势与评分": trends_page, "Top10 榜单": ranking_page,
              "类型与人物": profiles_page, "电影推荐": recommendation_page, "评分预测": prediction_page}[page]
    render(movies=movies, tables=tables, manifest=manifest, quality=quality, fingerprint=fingerprint, catalog=catalog)
