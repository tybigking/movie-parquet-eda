"""Measure local Streamlit script execution, not browser/network page-load time."""
from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from streamlit.testing.v1 import AppTest
from src.config import ROOT


def main():
    start = time.perf_counter()
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    cold = time.perf_counter() - start
    assert not app.exception and not app.error
    timings = {}
    for page in ["数据概览", "趋势与评分", "类型与人物", "评分预测", "电影推荐"]:
        app.sidebar.radio[0].set_value(page).run()
        samples = []
        for _ in range(3):
            start = time.perf_counter()
            app.run()
            samples.append(time.perf_counter() - start)
            assert not app.exception and not app.error
        timings[page] = {"median_seconds": round(statistics.median(samples), 4),
                         "samples_seconds": [round(value, 4) for value in samples],
                         "initial_charts": len(app.get("plotly_chart"))}
    baseline = {"数据概览": .871, "趋势与评分": .593, "类型与人物": .368,
                "评分预测": .718, "电影推荐": 1.319}
    result = {"date": "2026-12-15", "method": "Local AppTest server execution; warm median of 3 runs. Baseline: one warm run on the original UI. Excludes browser/network rendering; fewer initial charts are intentional.",
              "cold_seconds": round(cold, 4), "baseline_warm_seconds": baseline, "optimized": timings}
    from src.analysis import filter_movies
    from src.charts import histogram, group_boxplot
    from src.services import load_verified_data
    tables, _, _ = load_verified_data()
    movies = filter_movies(tables["movies"])
    result["figure_json_bytes"] = {
        "baseline_commit": "3a985ac4a2955c59825e0ffe2cc91a25239f9a63",
        "histogram": {"before": 58249, "after": len(histogram(movies).to_json().encode("utf-8"))},
        "genre_boxplot": {"before": 318280, "after": len(group_boxplot(movies, tables["movie_genres"]).to_json().encode("utf-8"))}}
    (ROOT / "reports" / "ui_performance.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
