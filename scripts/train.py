import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.data import load_tables
from src.modeling import train_models

if __name__ == "__main__":
    summary = train_models(*load_tables())
    print(json.dumps({key: summary[key] for key in ["selected_model", "development_rows", "test_rows", "selected_metrics"]}, ensure_ascii=True, indent=2))
