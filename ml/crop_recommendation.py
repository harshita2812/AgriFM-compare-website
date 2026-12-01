from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib


ARTIFACT = Path(__file__).resolve().parent / "artifacts" / "crop_recommendation.joblib"
METADATA = ARTIFACT.with_suffix(".json")
_MODEL: Any = None


def predict(values: dict[str, float]) -> dict[str, Any]:
    global _MODEL
    if not ARTIFACT.exists():
        return {
            "available": False,
            "error": "Crop recommendation model artifact has not been trained.",
        }

    if _MODEL is None:
        _MODEL = joblib.load(ARTIFACT)

    metadata = json.loads(METADATA.read_text(encoding="utf-8"))
    feature_names = metadata["feature_names"]
    feature_row = [[values[name] for name in feature_names]]
    # A one-row advisory prediction gains nothing from spawning a process pool.
    # Thread execution also works in restricted desktop/server environments.
    with joblib.parallel_backend("threading", n_jobs=1):
        probabilities = _MODEL.predict_proba(feature_row)[0]
    ranked = sorted(
        zip(_MODEL.classes_, probabilities),
        key=lambda item: item[1],
        reverse=True,
    )
    top_three = [
        {"crop": crop, "probability": round(float(probability), 4)}
        for crop, probability in ranked[:3]
    ]
    confidence = float(ranked[0][1])

    return {
        "available": True,
        "recommended_crop": ranked[0][0],
        "confidence": round(confidence, 4),
        "low_confidence": confidence < 0.7,
        "confidence_warning": "Low confidence, treat as a hint only" if confidence < 0.7 else None,
        "top_3": top_three,
        "alternatives": [
            {"crop": crop, "confidence": round(float(probability), 4)}
            for crop, probability in ranked[1:4]
        ],
        "model": {
            "type": metadata["model_type"],
            "dataset_rows": metadata["dataset_rows"],
            "cross_validation": metadata.get("evaluation"),
            "source_license_status": metadata.get("source_license_status", "declared_unverified"),
            "dataset_source": metadata.get("dataset_source"),
            "seed": metadata["seed"],
        },
    }
