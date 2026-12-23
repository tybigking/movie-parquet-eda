"""Validate stored assets and build exactly the inputs expected by the rating pipeline."""
from __future__ import annotations

import joblib
import numpy as np
import pandas as pd

from src.config import ROOT, assert_version, file_hash, load_config, processed_dir, read_json, version_id
from src.data import load_tables


def workspace_fingerprint() -> tuple:
    config = load_config()
    files = [ROOT / "config.yaml", ROOT / config["data"]["movies"], ROOT / config["data"]["credits"],
             processed_dir() / "manifest.json"]
    files += list(processed_dir().glob("*.parquet"))
    files += list((ROOT / "artifacts").glob("*.joblib"))
    files += list((ROOT / "reports").glob("*.json"))
    return tuple((str(path.relative_to(ROOT)), path.stat().st_size, path.stat().st_mtime_ns)
                 for path in sorted(set(files)) if path.is_file())


def load_verified_data():
    tables, manifest = load_tables()
    config = load_config()
    hashes = {name: file_hash(ROOT / config["data"][name]) for name in ["movies", "credits"]}
    if version_id(hashes, config) != manifest["data_version"]:
        raise ValueError("原始数据或配置已更新，请先重新生成清洗数据、模型和推荐索引。")
    for name, digest in manifest["outputs"].items():
        if file_hash(processed_dir() / f"{name}.parquet") != digest:
            raise ValueError(f"清洗文件 {name} 已改变，请重新运行数据准备。")
    quality = read_json(ROOT / "reports" / "data_quality.json")
    return tables, manifest, quality


def load_rating_model(manifest: dict) -> dict:
    path = ROOT / "artifacts" / "rating_model.joblib"
    summary = read_json(ROOT / "reports" / "model_summary.json")
    assert_version(summary, manifest)
    if file_hash(path) != summary["model_sha256"]:
        raise ValueError("评分模型文件与评估记录不一致，请重新训练。")
    model = joblib.load(path)
    assert_version(model["metadata"], manifest)
    return model


def load_recommendation_index(manifest: dict) -> dict:
    path = ROOT / "artifacts" / "recommender.joblib"
    summary = read_json(ROOT / "reports" / "recommendation_summary.json")
    assert_version(summary, manifest)
    if file_hash(path) != summary["index_sha256"]:
        raise ValueError("推荐索引文件与当前报告不一致，请重新构建。")
    index = joblib.load(path)
    assert_version(index["metadata"], manifest)
    return index


def prediction_frame(budget: float | None, runtime: float | None, year: int, month: int,
                     language: str, genres: list[int], countries: list[str],
                     directors: list[int] | None = None, actors: list[int] | None = None) -> pd.DataFrame:
    if not 1 <= month <= 12 or not 1888 <= year <= 2100:
        raise ValueError("请提供有效的上映年份和月份。")
    if budget is not None and (not np.isfinite(budget) or budget < 0):
        raise ValueError("预算必须为非负有限值，或选择未知。")
    if runtime is not None and (not np.isfinite(runtime) or runtime <= 0):
        raise ValueError("已知片长必须大于 0，或选择未知。")
    budget_unknown = budget is None or budget == 0
    return pd.DataFrame([{"budget_log": np.nan if budget_unknown else np.log1p(budget),
                          "runtime_clean": np.nan if runtime is None else runtime, "release_year": float(year),
                          "month_sin": np.sin(2 * np.pi * month / 12), "month_cos": np.cos(2 * np.pi * month / 12),
                          "budget_missing": int(budget_unknown), "runtime_missing": int(runtime is None),
                          "original_language": language, "genre_ids": list(genres), "country_codes": list(countries),
                          "director_ids": list(directors or []), "top_cast_ids": list(actors or [])[:3]}])
