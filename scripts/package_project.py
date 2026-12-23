"""Create a reviewable course submission without environments, Git internals or credentials."""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.config import ROOT, file_hash
from src.services import load_rating_model, load_recommendation_index, load_verified_data


def main():
    _, manifest, _ = load_verified_data()
    load_rating_model(manifest)
    load_recommendation_index(manifest)
    root_files = ["README.md", "README.en.md", "PLAN.md", "app.py", "config.yaml", "pyproject.toml",
                  "requirements.txt", "requirements.lock.txt", "setup.ps1", "run.ps1", ".gitignore", ".gitattributes",
                  "tmdb_5000_movies.csv", "tmdb_5000_credits.csv"]
    files = [ROOT / name for name in root_files]
    allowed = {"src": {".py", ".css"}, "design-system": {".md"}, "scripts": {".py"}, "tests": {".py"}, ".streamlit": {".toml"},
               "docs": {".md", ".png"}, "reports": {".csv", ".json", ".md", ".html", ".xml"},
               "data/processed": {".parquet", ".json"}, "artifacts": {".joblib"}}
    for directory, suffixes in allowed.items():
        files += [path for path in (ROOT / directory).rglob("*") if path.is_file()
                  and path.suffix in suffixes and "__pycache__" not in path.parts]
    hashes = {path.relative_to(ROOT).as_posix(): file_hash(path) for path in sorted(set(files))}
    output = ROOT / "dist" / "MovieScope-course-project.zip"
    output.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for name in hashes:
            archive.write(ROOT / name, "MovieScope/" + name)
        archive.writestr("MovieScope/SUBMISSION_MANIFEST.json", json.dumps({"data_version": manifest["data_version"], "files": hashes}, ensure_ascii=False, indent=2))
    with zipfile.ZipFile(output) as archive:
        assert archive.testzip() is None
    print(json.dumps({"path": str(output), "bytes": output.stat().st_size, "files": len(hashes) + 1,
                      "sha256": file_hash(output)}, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
