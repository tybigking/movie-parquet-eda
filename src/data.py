"""Strict JSON parsing, one-to-one joins and traceable cleaning."""
from __future__ import annotations

import json
from collections import Counter

import numpy as np
import pandas as pd

from src.config import ROOT, file_hash, load_config, processed_dir, read_json, version_id, write_json

MOVIE_FIELDS = [
    "budget", "genres", "homepage", "id", "keywords", "original_language",
    "original_title", "overview", "popularity", "production_companies",
    "production_countries", "release_date", "revenue", "runtime",
    "spoken_languages", "status", "tagline", "title", "vote_average", "vote_count",
]
JSON_FIELDS = ["genres", "keywords", "production_companies", "production_countries", "spoken_languages"]
NUMERIC_FIELDS = ["budget", "revenue", "runtime", "popularity", "vote_average", "vote_count"]
GENRE_LABELS = {
    "Action": "动作", "Adventure": "冒险", "Animation": "动画", "Comedy": "喜剧",
    "Crime": "犯罪", "Documentary": "纪录片", "Drama": "剧情", "Family": "家庭",
    "Fantasy": "奇幻", "Foreign": "外国电影", "History": "历史", "Horror": "恐怖",
    "Music": "音乐", "Mystery": "悬疑", "Romance": "爱情", "Science Fiction": "科幻",
    "TV Movie": "电视电影", "Thriller": "惊悚", "War": "战争", "Western": "西部",
}
LANGUAGE_LABELS = {"en": "英语", "fr": "法语", "es": "西班牙语", "de": "德语", "zh": "汉语",
                   "cn": "粤语", "ja": "日语", "ko": "韩语", "hi": "印地语", "it": "意大利语",
                   "ru": "俄语", "pt": "葡萄牙语", "ar": "阿拉伯语", "da": "丹麦语"}
LIST_COLUMNS = ["genre_ids", "genre_names", "keyword_ids", "keyword_names", "country_codes",
                "country_names", "director_ids", "director_names", "cast_ids", "cast_names",
                "top_cast_ids", "top_cast_names"]


class DataValidationError(ValueError):
    """Source data cannot safely be transformed."""


def parse_list(value: str, movie_id: int, field: str) -> list[dict]:
    try:
        result = json.loads(value)
    except (TypeError, json.JSONDecodeError) as error:
        raise DataValidationError(f"电影 {movie_id}，字段 {field}：JSON 无法解析") from error
    if not isinstance(result, list) or not all(isinstance(item, dict) for item in result):
        raise DataValidationError(f"电影 {movie_id}，字段 {field}：应为对象列表")
    return result


def _check_ids(frame: pd.DataFrame, key: str, label: str) -> pd.DataFrame:
    result = frame.copy()
    ids = pd.to_numeric(result[key], errors="coerce")
    if ids.isna().any() or (~np.isfinite(ids)).any() or (ids <= 0).any() or (ids % 1 != 0).any():
        raise DataValidationError(f"{label} 的 {key} 存在缺失或无效 ID")
    result[key] = ids.astype("int64")
    if result[key].duplicated().any():
        duplicate = result.loc[result[key].duplicated(), key].tolist()[:5]
        raise DataValidationError(f"{label} 的 {key} 重复：{duplicate}，不能直接关联")
    return result


def clean_frames(movies: pd.DataFrame, credits: pd.DataFrame, minimum_votes: int = 50) -> tuple[dict, dict]:
    for frame, required, label in [(movies, MOVIE_FIELDS, "电影表"),
                                   (credits, ["movie_id", "title", "cast", "crew"], "演职员表")]:
        missing = set(required) - set(frame.columns)
        if missing:
            raise DataValidationError(f"{label} 缺少字段：{sorted(missing)}")
    raw = movies.fillna("").copy()
    raw_credits = credits.fillna("").copy()
    movies = _check_ids(raw, "id", "电影表")
    credits = _check_ids(raw_credits, "movie_id", "演职员表")
    matched = set(movies.id) & set(credits.movie_id)
    joined = movies[["id", "title"]].merge(credits[["movie_id", "title"]],
                                           left_on="id", right_on="movie_id", how="left",
                                           validate="one_to_one", suffixes=("", "_credits"))
    unmatched = sorted(set(movies.id) - matched)
    extra = sorted(set(credits.movie_id) - matched)
    title_mismatches = joined.loc[joined.title_credits.notna() & (joined.title != joined.title_credits), "id"].tolist()
    if unmatched or extra or title_mismatches:
        raise DataValidationError(f"两表不一致：主表未匹配 {len(unmatched)}，多余 {len(extra)}，片名冲突 {len(title_mismatches)}")

    quality = {
        "rows": len(movies), "movie_fields": len(raw.columns), "credits_fields": len(raw_credits.columns),
        "missing_cells": {col: int(raw[col].astype(str).str.strip().eq("").sum()) for col in raw},
        "zero_counts": {}, "invalid_numeric": {}, "negative_counts": {}, "empty_lists": {},
        "json_object_counts": {}, "matched_credits": len(matched), "unmatched_ids": unmatched,
        "extra_credits_ids": extra, "title_mismatch_ids": title_mismatches,
        "status_counts": {str(k): int(v) for k, v in movies.status.value_counts().items()},
        "duplicate_titles_excess": int(movies.title.duplicated().sum()),
    }
    parsed = {}
    for col in JSON_FIELDS:
        parsed[col] = [parse_list(value, int(mid), col) for value, mid in zip(movies[col], movies.id)]
        quality["empty_lists"][col] = sum(not items for items in parsed[col])
        quality["json_object_counts"][col] = sum(len(items) for items in parsed[col])
    for col in NUMERIC_FIELDS:
        values = pd.to_numeric(movies[col], errors="coerce")
        invalid = ~np.isfinite(values.to_numpy(dtype=float, na_value=np.nan))
        quality["invalid_numeric"][col] = int((invalid & raw[col].astype(str).str.strip().ne("")).sum())
        quality["zero_counts"][col] = int(values.eq(0).sum())
        quality["negative_counts"][col] = int(values.lt(0).sum())
        movies[col] = values.where(~invalid, np.nan).astype(float)

    dates = pd.to_datetime(movies.release_date, format="%Y-%m-%d", errors="coerce")
    quality["invalid_or_missing_dates"] = int(dates.isna().sum())
    movies["release_date"] = dates
    movies["release_year"] = dates.dt.year
    movies["release_month"] = dates.dt.month
    movies["release_quarter"] = dates.dt.quarter
    movies["decade"] = (dates.dt.year // 10) * 10
    movies["month_sin"] = np.sin(2 * np.pi * movies.release_month / 12)
    movies["month_cos"] = np.cos(2 * np.pi * movies.release_month / 12)
    for field in ["budget", "runtime"]:
        movies[f"{field}_clean"] = movies[field].where(movies[field] > 0, np.nan)
        movies[f"{field}_missing"] = movies[f"{field}_clean"].isna().astype(int)
    movies["budget_log"] = np.log1p(movies.budget_clean)
    movies["revenue_unknown"] = movies.revenue.le(0) | movies.revenue.isna()
    for prefix, field in [("genre", "genres"), ("keyword", "keywords")]:
        movies[f"{prefix}_ids"] = [[int(item["id"]) for item in items] for items in parsed[field]]
        movies[f"{prefix}_names"] = [[str(item["name"]) for item in items] for items in parsed[field]]
    movies["country_codes"] = [[str(item["iso_3166_1"]) for item in items] for items in parsed["production_countries"]]
    movies["country_names"] = [[str(item["name"]) for item in items] for items in parsed["production_countries"]]

    directors, actors, person_meta = [], [], []
    cast_objects = crew_objects = empty_crew = 0
    for row in credits.itertuples(index=False):
        cast = parse_list(row.cast, row.movie_id, "cast")
        crew = parse_list(row.crew, row.movie_id, "crew")
        cast_objects += len(cast)
        crew_objects += len(crew)
        empty_crew += not crew
        by_director = {}
        for person in crew:
            if person.get("job") == "Director":
                by_director[int(person["id"])] = str(person["name"])
        by_actor = {}
        for person in sorted(cast, key=lambda p: p["order"]):
            pid = int(person["id"])
            if pid not in by_actor:
                by_actor[pid] = {"movie_id": row.movie_id, "person_id": pid,
                                 "name": str(person["name"]), "order": int(person["order"]), "characters": []}
            if person.get("character"):
                by_actor[pid]["characters"].append(str(person["character"]))
        directors.extend({"movie_id": row.movie_id, "person_id": pid, "name": name} for pid, name in by_director.items())
        actors.extend(by_actor.values())
        actor_items = list(by_actor.values())
        person_meta.append({"id": row.movie_id, "director_ids": list(by_director),
                            "director_names": list(by_director.values()), "cast_ids": list(by_actor),
                            "cast_names": [a["name"] for a in actor_items],
                            "top_cast_ids": [a["person_id"] for a in actor_items[:3]],
                            "top_cast_names": [a["name"] for a in actor_items[:3]]})
    movies = movies.merge(pd.DataFrame(person_meta), on="id", how="left", validate="one_to_one")
    movies["director_missing"] = movies.director_ids.map(len).eq(0)
    movies["cast_missing"] = movies.cast_ids.map(len).eq(0)
    movies["has_score"] = movies.vote_count.gt(0) & movies.vote_average.gt(0) & movies.vote_average.le(10)
    movies["is_released"] = movies.status.eq("Released")
    movies["model_eligible"] = (movies.is_released & movies.has_score & movies.vote_count.ge(minimum_votes)
                                & movies.release_date.notna())
    director_table = pd.DataFrame(directors, columns=["movie_id", "person_id", "name"])
    cast_table = pd.DataFrame(actors, columns=["movie_id", "person_id", "name", "order", "characters"])
    genres = [{"movie_id": mid, "genre_id": int(item["id"]), "name": item["name"],
               "label": GENRE_LABELS.get(item["name"], item["name"])}
              for mid, items in zip(movies.id, parsed["genres"]) for item in items]
    countries = [{"movie_id": mid, "code": item["iso_3166_1"], "name": item["name"]}
                 for mid, items in zip(movies.id, parsed["production_countries"]) for item in items]
    tables = {"movies": movies, "movie_genres": pd.DataFrame(genres).drop_duplicates(["movie_id", "genre_id"]),
              "movie_countries": pd.DataFrame(countries).drop_duplicates(["movie_id", "code"]),
              "movie_directors": director_table, "movie_cast": cast_table}
    quality.update({"missing_directors": int(movies.director_missing.sum()),
                    "empty_cast": int(movies.cast_missing.sum()), "empty_crew": int(empty_crew),
                    "multi_director_movies": int(movies.director_ids.map(len).gt(1).sum()),
                    "unique_directors": int(director_table.person_id.nunique()),
                    "unique_actors": int(cast_table.person_id.nunique()),
                    "cast_objects": cast_objects, "crew_objects": crew_objects,
                    "relation_rows": {name: len(table) for name, table in tables.items()}})
    steps = [("原始电影", pd.Series(True, index=movies.index)), ("已上映", movies.is_released),
             ("已上映且有有效评分", movies.is_released & movies.has_score),
             (f"再要求至少 {minimum_votes} 票", movies.is_released & movies.has_score & movies.vote_count.ge(minimum_votes)),
             ("再要求有效上映日期（模型样本）", movies.model_eligible)]
    quality["sample_flow"] = [{"step": name, "remaining": int(mask.sum())} for name, mask in steps]
    quality["date_min"] = str(dates.min().date())
    quality["date_max"] = str(dates.max().date())
    return tables, quality


def prepare_data() -> dict:
    config = load_config()
    paths = {key: ROOT / config["data"][key] for key in ["movies", "credits"]}
    for path in paths.values():
        if not path.is_file():
            raise FileNotFoundError(f"缺少原始文件：{path}")
    hashes = {key: file_hash(path) for key, path in paths.items()}
    raw = {key: pd.read_csv(path, keep_default_na=False) for key, path in paths.items()}
    if len(raw["movies"]) != config["data"]["expected_rows"]:
        raise DataValidationError("记录数与 config.yaml 基线不一致；请先核查数据，再更新配置。")
    tables, quality = clean_frames(raw["movies"], raw["credits"], config["analysis"]["minimum_votes"])
    destination = processed_dir()
    destination.mkdir(parents=True, exist_ok=True)
    for name, table in tables.items():
        table.to_parquet(destination / f"{name}.parquet", index=False)
    manifest = {"data_version": version_id(hashes, config), "source_hashes": hashes,
                "config": config, "rows": len(tables["movies"]),
                "outputs": {name: file_hash(destination / f"{name}.parquet") for name in tables}}
    write_json(destination / "manifest.json", manifest)
    write_json(ROOT / "reports" / "data_quality.json", quality)
    _write_quality_report(quality, manifest)
    return quality











def _write_quality_report(quality: dict, manifest: dict) -> None:
    lines = ["# 数据预处理与质量报告", "", f"数据版本：`{manifest['data_version']}`。原始文件保持不变。", "",
             "两表通过唯一电影 ID 一对一关联，主表保留全部电影；导演、演员按人物 ID 建立独立关系表。", "",
             "| 字段 | 空白数 | 零值数 | 空列表数 |", "| --- | ---: | ---: | ---: |"]
    for col in MOVIE_FIELDS:
        lines.append(f"| {col} | {quality['missing_cells'][col]} | {quality['zero_counts'].get(col, '—')} | {quality['empty_lists'].get(col, '—')} |")
    lines += ["", "预算、片长非正值派生为未知值并增加缺失标记；原值保留。票房零值不能据此判定商业失败。未评分不填补为平均分。", "",
              "## 演职员覆盖", "", f"匹配 {quality['matched_credits']} 部；无导演 {quality['missing_directors']} 部；空演员名单 {quality['empty_cast']} 部；多导演 {quality['multi_director_movies']} 部。", "",
              "## 样本筛选", "", "| 步骤 | 剩余电影数 | 本步骤排除数 |", "| --- | ---: | ---: |"]
    previous = quality["rows"]
    for step in quality["sample_flow"]:
        lines.append(f"| {step['step']} | {step['remaining']} | {previous - step['remaining']} |")
        previous = step["remaining"]
    lines += ["", "## 文件版本", ""]
    lines += [f"- {name} SHA-256：`{digest}`" for name, digest in manifest["source_hashes"].items()]
    (ROOT / "reports" / "DATA_QUALITY.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def load_tables() -> tuple[dict[str, pd.DataFrame], dict]:
    directory = processed_dir()
    manifest = read_json(directory / "manifest.json")
    tables = {name: pd.read_parquet(directory / f"{name}.parquet") for name in manifest["outputs"]}
    for col in LIST_COLUMNS:
        tables["movies"][col] = tables["movies"][col].map(list)
    return tables, manifest
