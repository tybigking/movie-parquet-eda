"""Run from any working directory: python scripts/prepare_data.py."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.data import prepare_data

if __name__ == "__main__":
    quality = prepare_data()
    print(json.dumps({key: quality[key] for key in ["rows", "matched_credits", "missing_directors", "empty_cast", "sample_flow"]}, ensure_ascii=True, indent=2))
