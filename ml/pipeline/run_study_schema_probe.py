"""Evaluate the models on AgriFieldNet labels remapped to the study's crop schema.

AgriFieldNet (CC-BY-4.0; Uttar Pradesh, Rajasthan, Odisha, Bihar) contains four of the five study
crops. Its 13 source classes are remapped to the study schema:

    1 Wheat -> Wheat, 36 Rice -> Rice, 6 Sugarcane -> Sugarcane, 9 Maize -> Maize,
    every other source class -> other.   Cotton has no AgriFieldNet labels (support 0).

The evaluation reuses the cached pixel sample and frozen-encoder features of the AgriFieldNet probe
run (same 70,881 pixels, same grouped field-ID 5-fold split, seed 42) and the same heads:
StandardScaler + multinomial LogisticRegression (C=1, lbfgs) for the spectral/ResNet-50/Prithvi
features, plus a 100-tree Random Forest on the 10 spectral bands. Metrics are computed on
out-of-fold predictions with a 1,000-resample field-ID cluster bootstrap. Results are not
region-specific: AgriFieldNet does not cover Punjab, Maharashtra or Karnataka.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml.pipeline.run_agrifieldnet_baseline import atomic_write_json, field_kfold, git_revision, sha256  # noqa: E402

STUDY_CLASSES = {1: "Wheat", 2: "Rice", 3: "Cotton", 4: "Sugarcane", 5: "Maize", 6: "other"}
SOURCE_TO_STUDY = {1: 1, 36: 2, 6: 4, 9: 5}  # everything else -> 6 (other); no Cotton source class
OTHER_ID = 6
SCOPE = ("AgriFieldNet labels remapped to the study crop schema (Wheat, Rice, Sugarcane, Maize, other; "
         "Cotton has no labels). AgriFieldNet covers Uttar Pradesh, Rajasthan, Odisha and Bihar; results are "
         "not specific to the selected region.")


def remap(labels: np.ndarray) -> np.ndarray:
    out = np.full(labels.shape, OTHER_ID, dtype=np.int64)
    for source, target in SOURCE_TO_STUDY.items():
        out[labels == source] = target
    return out


def confusion(pred: np.ndarray, true: np.ndarray, ids: list[int]) -> np.ndarray:
    index = {value: position for position, value in enumerate(ids)}
    matrix = np.zeros((len(ids), len(ids)), dtype=np.int64)
    np.add.at(matrix, (np.vectorize(index.get)(true), np.vectorize(index.get)(pred)), 1)
    return matrix


def summarize(matrix: np.ndarray, ids: list[int]) -> dict[str, Any]:
    support = matrix.sum(axis=1)
    predicted = matrix.sum(axis=0)
    tp = np.diag(matrix).astype(float)
    total = matrix.sum()
    f1 = np.divide(2 * tp, support + predicted, out=np.zeros(len(ids)), where=(support + predicted) > 0)
    iou_den = support + predicted - tp
    iou = np.divide(tp, iou_den, out=np.zeros(len(ids)), where=iou_den > 0)
    present = support > 0
    expected = float((support * predicted).sum()) / (total * total) if total else 0.0
    accuracy = float(tp.sum() / total) if total else 0.0
    kappa = (accuracy - expected) / (1 - expected) if expected < 1 else 0.0
    return {
        "overall_accuracy": accuracy,
        "macro_f1_present": float(f1[present].mean()),
        "mIoU": float(iou[present].mean()),
        "weighted_f1": float((f1 * support).sum() / total),
        "kappa": float(kappa),
        "per_class": {STUDY_CLASSES[class_id]: {"f1": float(f1[i]), "iou": float(iou[i]), "support": int(support[i])}
                      for i, class_id in enumerate(ids)},
    }


def bootstrap(pred: np.ndarray, true: np.ndarray, fields: np.ndarray, ids: list[int], seed: int, n: int = 1000) -> dict[str, Any]:
    unique = np.unique(fields)
    position = np.searchsorted(unique, fields)
    index = {value: i for i, value in enumerate(ids)}
    t = np.vectorize(index.get)(true)
    p = np.vectorize(index.get)(pred)
    k = len(ids)
    per_field = np.bincount(position * k * k + t * k + p, minlength=len(unique) * k * k).reshape(len(unique), k, k)
    rng = np.random.default_rng(seed)
    samples: dict[str, list[float]] = {}
    for _ in range(n):
        summary = summarize(per_field[rng.integers(0, len(unique), len(unique))].sum(axis=0), ids)
        for key in ("overall_accuracy", "macro_f1_present", "mIoU", "kappa"):
            samples.setdefault(key, []).append(summary[key])
        for name, values in summary["per_class"].items():
            if values["support"] > 0:
                samples.setdefault(f"f1:{name}", []).append(values["f1"])
                samples.setdefault(f"iou:{name}", []).append(values["iou"])
    return {key: {"lower": float(np.quantile(values, 0.025)), "upper": float(np.quantile(values, 0.975))}
            for key, values in samples.items()}


def fit_predict(name: str, x: np.ndarray, y: np.ndarray, folds, seed: int) -> tuple[np.ndarray, list[dict[str, Any]]]:
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler

    oof = np.full(y.shape, -1, dtype=np.int64)
    fold_info = []
    for fold, (train, test) in enumerate(folds):
        started = time.perf_counter()
        if name == "random_forest":
            model = RandomForestClassifier(n_estimators=100, random_state=seed, n_jobs=-1)
            model.fit(np.asarray(x[train], dtype=np.float32), y[train])
            oof[test] = model.predict(np.asarray(x[test], dtype=np.float32))
            converged = True
        else:
            scaler = StandardScaler().fit(np.asarray(x[train], dtype=np.float32))
            model = LogisticRegression(C=1.0, max_iter=1000, random_state=seed)
            model.fit(scaler.transform(np.asarray(x[train], dtype=np.float32)), y[train])
            oof[test] = model.predict(scaler.transform(np.asarray(x[test], dtype=np.float32)))
            converged = bool(np.max(model.n_iter_) < 1000)
        fold_info.append({"fold": fold, "test_pixels": int(test.sum()), "converged": converged,
                          "seconds": round(time.perf_counter() - started, 2)})
        print(json.dumps({"model": name, **fold_info[-1]}), flush=True)
    return oof, fold_info


MODELS = {
    "random_forest": ("Spectral RF", "Random Forest (100 trees) on 10 spectral bands", None),
    "spectral": ("Spectral linear", "Linear head on 10 spectral bands", None),
    "resnet50": ("ResNet-50", "Frozen ResNet-50 (ImageNet) + linear head", "features_resnet50"),
    "prithvi": ("Prithvi-EO-2.0", "Frozen Prithvi-EO-2.0-300M + linear head", "features_prithvi"),
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--probe-dir", type=Path, default=Path("D:/AgriFM-assets/evaluations/phase4-frozen-probe"))
    parser.add_argument("--output-dir", type=Path, default=Path("D:/AgriFM-assets/evaluations/phase5-study-schema"))
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    run_id = str(uuid.uuid4())
    sample = np.load(args.probe_dir / "sample.npz")
    labels = remap(sample["labels"])
    fields = sample["field_ids"]
    folds = field_kfold(fields, n_splits=5, seed=args.seed)
    present_ids = [class_id for class_id in STUDY_CLASSES if (labels == class_id).any()]
    probe_report = json.loads((args.probe_dir / "agrifieldnet_probe_prithvi_report.json").read_text(encoding="utf-8"))
    for model, (short, method, feature_file) in MODELS.items():
        x = sample["spectral"] if feature_file is None else np.load(args.probe_dir / f"{feature_file}.npy", mmap_mode="r")
        started = time.perf_counter()
        oof, fold_info = fit_predict(model, x, labels, folds, args.seed)
        matrix = confusion(oof, labels, present_ids)
        result = summarize(matrix, present_ids)
        result["per_class"]["Cotton"] = {"f1": None, "iou": None, "support": 0,
                                         "note": "AgriFieldNet has no Cotton labels; no Cotton metric can be computed."}
        encoder_meta = None
        if feature_file:
            encoder_meta = json.loads((args.probe_dir / f"{feature_file}.json").read_text(encoding="utf-8"))
        predictions = args.output_dir / f"study_schema_{model}_oof_predictions.npz"
        np.savez_compressed(predictions, predictions=oof, labels=labels, field_ids=fields)
        report = {
            "run_id": run_id, "model": model, "short_label": short, "method": method,
            "evaluation_status": "STUDY_SCHEMA_REMAP_EVALUATED", "scope": SCOPE,
            "class_mapping": {"Wheat": [1], "Rice": [36], "Sugarcane": [6], "Maize": [9], "Cotton": [],
                              "other": "all remaining AgriFieldNet classes"},
            "dataset": "AgriFieldNet Competition v1.0", "dataset_license": "CC-BY-4.0",
            "sample_pixels": int(len(labels)), "sample_fields": int(len(np.unique(fields))),
            "source_probe_run_id": probe_report["run_id"], "source_sample_sha256": probe_report.get("sample_sha256"),
            "split": "grouped field-ID 5-fold (seed 42), identical to the AgriFieldNet probe",
            "metrics": result,
            "confidence_intervals": bootstrap(oof, labels, fields, present_ids, args.seed),
            "bootstrap": {"method": "field_id_cluster_bootstrap", "n_resamples": 1000, "confidence_level": 0.95},
            "folds": fold_info,
            "inference_ms_per_tile": (encoder_meta or {}).get("inference_ms_per_tile"),
            "checkpoint_sha256": ((encoder_meta or {}).get("checkpoint") or {}).get("sha256"),
            "cross_validation_predictions": str(predictions),
            "cross_validation_predictions_sha256": sha256(predictions),
            "git_revision": git_revision(), "code_sha256": sha256(Path(__file__)),
            "seconds": round(time.perf_counter() - started, 2),
            "completed_at": datetime.now(timezone.utc).isoformat(),
        }
        atomic_write_json(args.output_dir / f"study_schema_{model}_report.json", report)
        print(json.dumps({"model": model, "accuracy": result["overall_accuracy"], "kappa": result["kappa"],
                          "per_class_f1": {k: v["f1"] for k, v in result["per_class"].items()}}), flush=True)
    print(json.dumps({"run_id": run_id, "status": "completed"}), flush=True)


if __name__ == "__main__":
    main()
