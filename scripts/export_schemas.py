"""Regenerate the JSON Schema documents for the browser and agent contracts."""

import json
from pathlib import Path

from csv_analysis_agent import schemas

MODELS = (
    schemas.DatasetConfiguration,
    schemas.AnalysisRequest,
    schemas.DescribeArgs,
    schemas.FilterArgs,
    schemas.AggregateArgs,
    schemas.QualityArgs,
    schemas.ChartArgs,
    schemas.Plan,
    schemas.Analysis,
    schemas.Explanation,
)

if __name__ == "__main__":
    destination = Path(__file__).resolve().parents[1] / "docs" / "schemas"
    destination.mkdir(parents=True, exist_ok=True)
    for model in MODELS:
        mode = "serialization" if model is schemas.Analysis else "validation"
        schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            **model.model_json_schema(mode=mode),
        }
        (destination / (model.__name__ + ".json")).write_text(
            json.dumps(schema, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
