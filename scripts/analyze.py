import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.analysis import export_analysis
from src.data import load_tables

if __name__ == "__main__":
    print(json.dumps(export_analysis(*load_tables()), ensure_ascii=True, indent=2))
