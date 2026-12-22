import json

import pandas as pd
import pytest

from src.analysis import (add_weighted_score, filter_movies, group_summary, score_prior,
                          top_movies)
from src.config import ROOT, file_hash, read_json
from src.data import DataValidationError, clean_frames, parse_list


def test_real_data_coverage_and_source_integrity(tables, bundle):
    movies = tables["movies"]
    manifest = bundle[1]
    assert len(movies) == 4803 and movies.id.nunique() == 4803
    for name, digest in manifest["source_hashes"].items():
        assert file_hash(ROOT / f"tmdb_5000_{name}.csv") == digest
    assert int(movies.director_missing.sum()) == 30
    assert int(movies.cast_missing.sum()) == 43
    assert int(movies.director_ids.map(len).gt(1).sum()) == 308
    assert int(movies.model_eligible.sum()) == 3652
    for name in ["movie_directors", "movie_cast"]:
        relation = tables[name]
        assert not relation.duplicated(["movie_id", "person_id"]).any()
        assert set(relation.movie_id).issubset(set(movies.id))
    avatar = movies.set_index("id").loc[19995]
    assert avatar.director_names == ["James Cameron"]
    assert avatar.top_cast_names == ["Sam Worthington", "Zoe Saldana", "Sigourney Weaver"]


def test_json_failure_identifies_movie_and_field():
    with pytest.raises(DataValidationError, match="123.*cast"):
        parse_list("[not json]", 123, "cast")
    with pytest.raises(DataValidationError):
        parse_list('{"name":"wrong shape"}', 123, "crew")
    assert parse_list("[]", 123, "cast") == []


def _small_raw_pair():
    movies = pd.read_csv(ROOT / "tmdb_5000_movies.csv", keep_default_na=False, nrows=3)
    credits = pd.read_csv(ROOT / "tmdb_5000_credits.csv", keep_default_na=False, nrows=3)
    return movies, credits


def test_null_people_and_duplicate_roles_preserve_movies():
    movies, credits = _small_raw_pair()
    cast = json.loads(credits.loc[0, "cast"])
    cast.append({**cast[0], "character": "Second role", "order": 100})
    credits.loc[0, "cast"] = json.dumps(cast)
    credits.loc[2, "cast"] = "[]"
    credits.loc[2, "crew"] = "[]"
    movies.loc[2, "runtime"] = 0
    movies.loc[2, "release_date"] = ""
    tables, quality = clean_frames(movies, credits.sample(frac=1, random_state=9))
    assert len(tables["movies"]) == len(movies)
    assert quality["empty_cast"] == 1 and quality["missing_directors"] == 1
    assert not tables["movie_cast"].duplicated(["movie_id", "person_id"]).any()
    first = tables["movie_cast"].loc[lambda frame: frame.movie_id.eq(19995) & frame.person_id.eq(cast[0]["id"])].iloc[0]
    assert first["order"] == 0 and "Second role" in first.characters
    third = tables["movies"].set_index("id").loc[int(movies.loc[2, "id"])]
    assert pd.isna(third.runtime_clean) and not third.model_eligible


def test_duplicate_and_unmatched_credits_are_rejected():
    movies, credits = _small_raw_pair()
    with pytest.raises(DataValidationError, match="重复"):
        clean_frames(movies, pd.concat([credits, credits.iloc[:1]], ignore_index=True))
    with pytest.raises(DataValidationError, match="未匹配"):
        clean_frames(movies, credits.iloc[:2])


def test_weighted_ranking_threshold_ties_and_stable_prior():
    movies = pd.DataFrame({"id": [3, 2, 1, 4], "vote_average": [10.0, 8.0, 8.0, 0.0],
                           "vote_count": [1, 50, 50, 0], "has_score": [True, True, True, False]})
    ranking = top_movies(movies, prior=7.0)
    assert ranking.id.tolist() == [1, 2]
    assert ranking.weighted_score.tolist() == [7.5, 7.5]
    filtered = add_weighted_score(movies.loc[movies.id.eq(1)], 7.0)
    assert filtered.weighted_score.iloc[0] == ranking.weighted_score.iloc[0]


def test_people_with_same_name_keep_separate_ids():
    movies = pd.DataFrame({"id": [1, 2], "vote_average": [6.0, 8.0], "has_score": [True, True]})
    relation = pd.DataFrame({"movie_id": [1, 1, 2], "person_id": [10, 10, 20], "name": ["Same", "Same", "Same"]})
    result = group_summary(movies, relation, "person_id").set_index("group_id")
    assert len(result) == 2 and result.loc[10, "count"] == 1
    assert result.loc[20, "mean_score"] == 8.0


def test_filters_and_multi_label_counts(tables):
    movies = filter_movies(tables["movies"], genres=["Animation"], languages=["en"], minimum_votes=50)
    assert movies.is_released.all() and movies.original_language.eq("en").all()
    assert movies.genre_names.map(lambda values: "Animation" in values).all()
    assert movies.vote_count.ge(50).all()
    grouped = group_summary(movies, tables["movie_genres"], "genre_id", "label")
    assert grouped.set_index("name").loc["动画", "count"] == len(movies)
