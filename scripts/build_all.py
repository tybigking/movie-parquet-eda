"""Rebuild all derived data, figures, models and sparse recommendation assets."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.analysis import export_analysis
from src.data import load_tables, prepare_data
from src.modeling import train_models
from src.recommendation import build_recommender


def main():
    quality = prepare_data()
    tables, manifest = load_tables()
    analysis = export_analysis(tables, manifest)
    model = train_models(tables, manifest)
    recommendations = build_recommender(tables, manifest)
    print(json.dumps({"data_version": manifest["data_version"], "movies": quality["rows"],
                      "model_samples": model["model_samples"], "selected_model": model["selected_model"],
                      "test_MAE": model["selected_metrics"]["MAE"],
                      "recommendation_modes": [row["mode"] for row in recommendations["modes"]]}, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
