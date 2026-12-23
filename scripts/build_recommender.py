import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.data import load_tables
from src.recommendation import build_recommender

if __name__ == "__main__":
    print(json.dumps(build_recommender(*load_tables()), ensure_ascii=True, indent=2))
