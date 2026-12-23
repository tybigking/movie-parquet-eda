from streamlit.testing.v1 import AppTest

from src.config import ROOT


def start_app():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    assert not app.exception and not app.error
    return app


def widget(elements, key):
    return next(element for element in elements if element.key == key)


def button(app, label):
    return next(element for element in app.button if element.label == label)


def select_tab(app, key, value):
    app.session_state[key] = value
    app.run()
    assert not app.exception and not app.error


def open_table(app, filename):
    app.session_state[f"detail-table-{filename}"] = True
    app.run()
    assert not app.exception


def test_six_pages_render_without_extra_navigation():
    app = start_app()
    assert app.metric[0].value == "4,795"
    assert len(app.sidebar.radio[0].options) == 6
    for page in ["趋势与评分", "Top10 榜单", "类型与人物", "电影推荐", "评分预测"]:
        app.sidebar.radio[0].set_value(page).run()
        assert not app.exception and not app.error, page


def test_preprocessing_uses_complete_sources_after_filtering():
    app = start_app()
    widget(app.multiselect, "filter_genres").set_value(["Animation"]).run()
    assert 0 < int(app.metric[0].value.replace(",", "")) < 4795
    select_tab(app, "overview_tab", "数据预处理")
    for label, value in [("原始电影", "4,803"), ("未记录导演", "30"), ("演员名单为空", "43")]:
        assert next(m for m in app.metric if m.label == label).value == value
    assert len(app.dataframe[0].value) == 5
    assert len(app.get("download_button")) == 1


def test_filters_aggregation_downloads_empty_state_and_reset():
    app = start_app()
    widget(app.multiselect, "filter_genres").set_value(["Animation"]).run()
    count = int(app.metric[0].value.replace(",", ""))
    app.sidebar.radio[0].set_value("趋势与评分").run()
    open_table(app, "yearly_filtered.csv")
    assert app.dataframe[0].value["电影数"].sum() == count
    select_tab(app, "trend_tab", "评分对比")
    open_table(app, "rating_comparison_filtered.csv")
    assert app.dataframe[0].value["名称"].str.len().min() > 0
    assert len(app.get("download_button")) == 1
    widget(app.slider, "filter_years").set_value((1916, 1916)).run()
    assert not app.exception and any("筛选结果为空" in i.value for i in app.info)
    app.sidebar.radio[0].set_value("数据概览").run()
    select_tab(app, "overview_tab", "数据预处理")
    assert next(m for m in app.metric if m.label == "原始电影").value == "4,803"
    button(app, "重置筛选").click().run()
    assert widget(app.multiselect, "filter_genres").value == []


def test_top10_metrics_and_composition_remain_available():
    app = start_app()
    app.sidebar.radio[0].set_value("Top10 榜单").run()
    open_table(app, "top10_filtered.csv")
    assert len(app.dataframe[0].value) == 10
    assert app.dataframe[0].value.iloc[0]["电影名称"] == "The Shawshank Redemption"
    for name in ["原始评分", "票房", "热度"]:
        widget(app.selectbox, "ranking_metric").set_value(name).run()
        assert not app.exception and len(app.dataframe[0].value) == 10
    select_tab(app, "ranking_tab", "榜单画像")
    assert len(app.get("plotly_chart")) == 2
    assert set(app.dataframe[0].value["范围"]) == {"Top10", "当前全部"}


def test_actor_search_shows_real_filmography():
    app = start_app()
    app.sidebar.radio[0].set_value("类型与人物").run()
    widget(app.radio, "profile_dimension").set_value("演员").run()
    widget(app.text_input, "profile_search_演员").set_value("Tom Hanks").run()
    open_table(app, "profile_works.csv")
    assert "Forrest Gump" in set(app.dataframe[0].value["电影名称"])
    assert not any(s.key == "profile_person" for s in app.selectbox)


def test_genres_directors_actors_and_decades_are_direct_choices():
    app = start_app()
    app.sidebar.radio[0].set_value("类型与人物").run()
    for dimension in ["电影类型", "导演", "演员", "年代"]:
        widget(app.radio, "profile_dimension").set_value(dimension).run()
        assert not app.exception and len(app.get("plotly_chart")) == (2 if dimension == "年代" else 1)
    widget(app.radio, "decade_metric").set_value("平均评分").run()
    open_table(app, "decades_filtered.csv")
    assert app.dataframe[0].value["电影数"].sum() == 4794  # One released film has no date.


def test_recommendation_has_one_action_and_excludes_inputs():
    app = start_app()
    app.sidebar.radio[0].set_value("电影推荐").run()
    assert not app.number_input and not any(r.key == "recommend_mode" for r in app.radio)
    assert not any(s.key == "recommended_detail" for s in app.selectbox)
    open_table(app, "recommendations_filtered.csv")
    assert 19995 not in set(app.dataframe[0].value["电影 ID"])
    widget(app.multiselect, "seed_movies").set_value([])
    button(app, "开始推荐").click().run()
    assert not app.exception and any(s.value == "热门推荐" for s in app.subheader)


def test_movie_dialog_can_continue_recommendations():
    app = start_app()
    app.sidebar.radio[0].set_value("电影推荐").run()
    next(b for b in app.button if b.key == "movie-detail-679").click().run()
    assert not app.exception and any(s.value == "Aliens" for s in app.subheader)
    button(app, "推荐相似电影").click().run()
    assert not app.exception and widget(app.multiselect, "seed_movies").value == [679]
    open_table(app, "recommendations_filtered.csv")
    assert 679 not in set(app.dataframe[0].value["电影 ID"])


def test_prediction_handles_unknown_inputs_and_extrapolation():
    app = start_app()
    app.sidebar.radio[0].set_value("评分预测").run()
    next(n for n in app.number_input if n.label == "预算（原始数值）").set_value(0.0)
    next(n for n in app.number_input if n.label == "片长（分钟）").set_value(0)
    next(n for n in app.number_input if n.label == "上映年份").set_value(2026)
    button(app, "估计电影评分").click().run()
    assert not app.exception and not app.error
    result = next(m for m in app.metric if m.label == "模型估计评分")
    assert 0 <= float(result.value.split("/")[0]) <= 10
    assert any("外推" in w.value for w in app.warning)


def test_required_figures_and_evaluation_load_only_on_request():
    app = start_app()
    assert len(app.get("plotly_chart")) == 2
    app.session_state["correlation_panel"] = True
    app.run()
    assert len(app.get("plotly_chart")) == 3
    app.sidebar.radio[0].set_value("评分预测").run()
    assert len(app.get("plotly_chart")) == 0
    select_tab(app, "prediction_tab", "影响因素")
    assert len(app.get("plotly_chart")) == 1
    select_tab(app, "prediction_tab", "模型评估")
    assert len(app.get("plotly_chart")) == 2
    assert next(m for m in app.metric if m.label == "测试电影").value == "731"
    app.session_state["model_errors"] = True
    app.run()
    assert len(app.get("plotly_chart")) == 3


def test_recommendation_batches_preserve_order_and_reset():
    app = start_app()
    app.sidebar.radio[0].set_value("电影推荐").run()
    cards = lambda: [m.value for m in app.markdown if '<article class="movie-card">' in m.value]
    initial = cards()
    assert len(initial) == 4
    button(app, "加载更多电影").click().run()
    assert len(cards()) == 8 and cards()[:4] == initial
    button(app, "加载更多电影").click().run()
    assert len(cards()) == 10
    widget(app.multiselect, "seed_movies").set_value([13])
    button(app, "开始推荐").click().run()
    assert not app.exception and len(cards()) == 4


def test_inactive_comparison_does_not_run_boxplot(monkeypatch):
    from src import ui

    calls = []
    original = ui.group_boxplot
    def tracked(*args, **kwargs):
        calls.append(True)
        return original(*args, **kwargs)
    monkeypatch.setattr(ui, "group_boxplot", tracked)
    app = start_app()
    app.sidebar.radio[0].set_value("趋势与评分").run()
    assert calls == []
    select_tab(app, "trend_tab", "评分对比")
    assert len(calls) == 1
