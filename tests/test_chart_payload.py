import numpy as np
import pandas as pd

from src.charts import group_boxplot, histogram


def test_histogram_preserves_all_valid_movies_including_maximum():
    frame = pd.DataFrame({"vote_average": [0, 1, 1, 5, 10, np.nan],
                          "has_score": [False, True, True, True, True, False]})
    figure = histogram(frame)
    assert len(figure.data[0].x) == 30
    assert sum(figure.data[0].y) == 4
    assert figure.data[0].y[-1] == 1


def test_boxplot_sends_statistics_instead_of_all_movie_scores():
    frame = pd.DataFrame({"id": range(100), "has_score": True,
                          "vote_average": [1, 2, 3, 4, 5] * 20, "original_language": "en"})
    figure = group_boxplot(frame)
    box = figure.data[0]
    assert list(box.q1) == [2] and list(box.median) == [3] and list(box.q3) == [4]
    assert list(box.lowerfence) == [1] and list(box.upperfence) == [5]
    assert box.y is None  # No repeated score vectors in the browser payload.
    assert list(box.x) == ["en"]  # Each precomputed box retains its category position.
