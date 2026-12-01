from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.dummy import DummyClassifier
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = Path(os.environ.get("AGRIFM_DATA_ROOT", ROOT / "ml" / "data"))
DEFAULT_DATASET = DATA_ROOT / "crop_dataset_rag_ready.json"
DEFAULT_ARTIFACT = ROOT / "ml" / "artifacts" / "crop_recommendation.joblib"

PATTERNS = {
    "nitrogen": r"nitrogen is ([+-]?(?:\d+(?:\.\d*)?|\.\d+))",
    "phosphorus": r"phosphorus is ([+-]?(?:\d+(?:\.\d*)?|\.\d+))",
    "potassium": r"potassium is ([+-]?(?:\d+(?:\.\d*)?|\.\d+))",
    "temperature": r"temperature is around ([+-]?(?:\d+(?:\.\d*)?|\.\d+))",
    "humidity": r"humidity ([+-]?(?:\d+(?:\.\d*)?|\.\d+))",
    "ph": r"Soil pH should be around ([+-]?(?:\d+(?:\.\d*)?|\.\d+))",
    "rainfall": r"rainfall about ([+-]?(?:\d+(?:\.\d*)?|\.\d+))",
}


def load_dataset(path: Path) -> tuple[list[list[float]], list[str]]:
    records = json.loads(path.read_text(encoding="utf-8"))
    features: list[list[float]] = []
    labels: list[str] = []

    for record in records:
        text = record["text"]
        values: dict[str, float] = {}
        for name, pattern in PATTERNS.items():
            match = re.search(pattern, text)
            if not match:
                raise ValueError(f"Could not parse {name} from record: {text}")
            values[name] = float(match.group(1))

        crop = record["metadata"]["crop"]
        features.append([values[name] for name in PATTERNS])
        labels.append(crop)

    return features, labels


def main() -> None:
    parser = argparse.ArgumentParser(description="Train a crop recommendation classifier")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--artifact", type=Path, default=DEFAULT_ARTIFACT)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    features, labels = load_dataset(args.dataset)
    model = Pipeline([
        ("scale", StandardScaler()),
        ("classifier", RandomForestClassifier(
            n_estimators=300,
            random_state=args.seed,
            n_jobs=1,
            class_weight="balanced",
        )),
    ])
    folds = StratifiedKFold(n_splits=5, shuffle=True, random_state=args.seed)
    model_scores = cross_val_score(model, features, labels, cv=folds, scoring="accuracy", n_jobs=1)
    majority_scores = cross_val_score(
        DummyClassifier(strategy="most_frequent"), features, labels,
        cv=folds, scoring="accuracy", n_jobs=1,
    )
    random_scores = cross_val_score(
        DummyClassifier(strategy="stratified", random_state=args.seed), features, labels,
        cv=folds, scoring="accuracy", n_jobs=1,
    )
    model.fit(features, labels)

    args.artifact.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, args.artifact)
    metadata = {
        "model_type": "RandomForestClassifier",
        "feature_names": list(PATTERNS),
        "classes": sorted(set(labels)),
        "dataset": "crop_dataset_rag_ready.json",
        "dataset_source": "https://www.kaggle.com/datasets/atharvaingle/crop-recommendation-dataset",
        "source_license_status": "declared_unverified",
        "source_license_note": "Kaggle page license metadata could not be retrieved from this environment; verify before redistribution or reuse.",
        "dataset_sha256": hashlib.sha256(args.dataset.read_bytes()).hexdigest(),
        "dataset_rows": len(labels),
        "dataset_size_bytes": args.dataset.stat().st_size,
        "evaluation": {
            "method": "5-fold stratified cross-validation",
            "seed": args.seed,
            "scoring": "accuracy",
            "fold_scores": [float(value) for value in model_scores],
            "mean": float(np.mean(model_scores)),
            "std": float(np.std(model_scores, ddof=1)),
            "baselines": {
                "majority_class": {"fold_scores": [float(value) for value in majority_scores], "mean": float(np.mean(majority_scores)), "std": float(np.std(majority_scores, ddof=1))},
                "stratified_random": {"fold_scores": [float(value) for value in random_scores], "mean": float(np.mean(random_scores)), "std": float(np.std(random_scores, ddof=1))},
            },
            "status": "experimental; source license and derived-file provenance unverified",
            "field_accuracy": None,
        },
        "seed": args.seed,
    }
    args.artifact.with_suffix(".json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )

    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()
