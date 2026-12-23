import joblib
import numpy as np
import pandas as pd
import pytest
from sklearn.base import clone

from src.analysis import filter_movies
from src.config import ROOT, assert_version
from src.modeling import INPUT_COLUMNS, MovieFeatures, chronological_split, date_folds
from src.recommendation import build_index, recommend
from src.services import prediction_frame


def test_temporal_partitions_never_share_dates(tables):
    eligible = tables["movies"].loc[tables["movies"].model_eligible]
    development, test = chronological_split(eligible)
    assert development.release_date.max() < test.release_date.min()
    assert not set(development.id).intersection(test.id)
    validation_ids = []
    for train, valid in date_folds(development):
        assert development.iloc[train].release_date.max() < development.iloc[valid].release_date.min()
        assert not set(train).intersection(valid)
        validation_ids.extend(development.iloc[valid].id.tolist())
    assert len(validation_ids) == len(set(validation_ids))


def test_preprocessor_only_learns_training_values(tables):
    training = tables["movies"].head(50)[INPUT_COLUMNS].copy()
    transformer = MovieFeatures(people=True).fit(training)
    learned_median = transformer.numeric_.named_steps["impute"].statistics_[0]
    validation = training.head(1).copy()
    validation["genre_ids"] = [[999999999]]
    validation["director_ids"] = [[999999999]]
    validation["original_language"] = "unseen_language"
    validation["budget_log"] = 1e9
    encoded = transformer.transform(validation)
    assert encoded.shape[1] == len(transformer.get_feature_names_out())
    assert transformer.numeric_.named_steps["impute"].statistics_[0] == learned_median
    assert not any("999999999" in feature for feature in transformer.tags_.get_feature_names_out())


def test_unknown_missing_prediction_and_reload(model, tables, tmp_path):
    query = prediction_frame(None, None, 2026, 12, "zz", [999999], ["ZZ"], [999999], [999999])
    value = model["pipeline"].predict(query)
    assert np.isfinite(value).all()
    path = tmp_path / "model.joblib"
    joblib.dump(model, path)
    np.testing.assert_allclose(joblib.load(path)["pipeline"].predict(query), value)
    assert not {"vote_average", "vote_count", "revenue", "popularity", "weighted_score", "id"}.intersection(INPUT_COLUMNS)


def test_saved_test_predictions_and_metrics_match(model, tables):
    records = pd.read_csv(ROOT / "reports" / "model_predictions.csv")
    frame = tables["movies"].set_index("id").loc[records.id]
    values = model["pipeline"].predict(frame[INPUT_COLUMNS])
    np.testing.assert_allclose(values, records.predicted, atol=1e-10)
    mae = np.mean(np.abs(values - frame.vote_average.to_numpy()))
    assert mae == pytest.approx(model["metadata"]["selected_metrics"]["MAE"])


@pytest.mark.parametrize("mode", ["基础内容", "加入人物"])
def test_recommendation_filters_seeds_and_row_mapping(index, tables, mode):
    movies = tables["movies"]
    candidates = filter_movies(movies, years=(2000, 2016), genres=["Action"], minimum_votes=50)
    first = recommend(index, movies, candidates, [19995, 285, 19995], k=10, mode=mode)
    second = recommend(index, movies, candidates.iloc[::-1], [19995, 285], k=10, mode=mode)
    assert not set(first.id).intersection({19995, 285})
    assert first.id.is_unique and set(first.id).issubset(set(candidates.id))
    assert first.id.tolist() == second.id.tolist()
    assert first.reason.str.len().gt(0).all()
    assert first.similarity.between(0, 1.00000001).all()


def test_cold_start_small_empty_and_zero_content(index, tables):
    movies = tables["movies"]
    small = filter_movies(movies).head(3)
    cold = recommend(index, movies, small, [], k=10)
    assert len(cold) <= 3 and cold.fallback.all() and cold.similarity.isna().all()
    empty = recommend(index, movies, movies.head(0), [19995])
    assert empty.empty
    no_content = small.copy()
    for column in ["genre_ids", "keyword_ids", "director_ids", "top_cast_ids"]:
        no_content[column] = [[] for _ in range(len(no_content))]
    no_content["overview"] = ""
    empty_index = build_index(no_content, "test")
    result = recommend(empty_index, no_content, no_content, [int(no_content.id.iloc[0])])
    assert result.fallback.all() and int(no_content.id.iloc[0]) not in set(result.id)


def test_version_mismatch_is_explicit():
    with pytest.raises(ValueError, match="版本不匹配"):
        assert_version({"data_version": "old"}, {"data_version": "new"})
