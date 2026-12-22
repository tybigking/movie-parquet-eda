"""Project paths, configuration and artifact version checks."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_config() -> dict:
    with (ROOT / "config.yaml").open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def version_id(hashes: dict, config: dict) -> str:
    payload = json.dumps({"sources": hashes, "config": config, "schema": 1}, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


def processed_dir() -> Path:
    return ROOT / load_config()["data"]["processed"]


def assert_version(asset: dict, manifest: dict) -> None:
    if asset["data_version"] != manifest["data_version"]:
        raise ValueError("数据版本不匹配，请重新执行训练与推荐索引构建脚本。")
