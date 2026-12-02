"""Copy the key fields of completed benchmark reports into the repository.

The full reports (with per-field train/test lists, confusion matrices, and prediction artifacts)
stay under ``AGRIFM_ASSET_ROOT/evaluations``. This script writes trimmed, committed copies to
``reports/evaluation/snapshots/<run-folder>/`` so the dashboard can show real results on a machine
without the asset drive. Each snapshot records the SHA-256 of the full source report. Values are
copied, never recomputed or rounded.

Usage:  python scripts/snapshot_reports.py [--asset-root D:\\AgriFM-assets]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_DIR = ROOT / "reports" / "evaluation" / "snapshots"
SOURCES = [
    "phase3-cv-scaled/agrifieldnet_spectral_rf_report.json",
    "phase3-cv-reduced-v2/agrifieldnet_spectral_rf_report.json",
    *[f"phase4-frozen-probe/agrifieldnet_probe_{model}_report.json"
      for model in ("spectral", "resnet50", "prithvi", "satmae", "croma")],
    *[f"phase5-study-schema/study_schema_{model}_report.json"
      for model in ("random_forest", "spectral", "resnet50", "prithvi")],
]
TOP_LEVEL = (
    "run_id", "benchmark", "evaluation_status", "evaluation_label", "scope", "dataset", "dataset_license",
    "dataset_manifest_sha256", "git_revision", "completed_at", "cross_validation_sample_count",
    "cross_validation_field_count", "configuration", "model", "model_id", "model_name", "model_note",
    "blocked_reason", "sample_sha256", "sample_identity_with_reference", "input_normalisation",
    "cross_validation_predictions", "cross_validation_predictions_sha256", "dependency_versions",
)
FOLD_KEYS = (
    "fold", "train_field_count", "test_field_count", "train_pixel_count", "test_pixel_count",
    "per_class_support_all_13", "overall_accuracy", "macro_f1_present", "macro_f1_all_13_classes",
    "weighted_f1", "mIoU", "head_iterations", "head_converged",
)


def trim(report: dict, source: Path) -> dict:
    out = {key: report[key] for key in TOP_LEVEL if key in report}
    encoder = report.get("encoder") or {}
    if encoder:
        out["encoder"] = {key: encoder[key] for key in (
            "status", "checkpoint", "preprocessing", "inference_ms_per_tile", "inference_seconds_total", "tiles_encoded")
            if key in encoder}
    cross_validation = report.get("cross_validation")
    if cross_validation:
        out["cross_validation"] = {
            "method": cross_validation.get("method"),
            "n_splits": cross_validation.get("n_splits"),
            "seed": cross_validation.get("seed"),
            "scope": cross_validation.get("scope"),
            "summary": cross_validation.get("summary"),
            "field_bootstrap": {key: cross_validation.get("field_bootstrap", {}).get(key) for key in (
                "method", "resampling_unit", "n_resamples", "confidence_level", "seed", "confidence_intervals")},
            "folds": [{key: fold[key] for key in FOLD_KEYS if key in fold} for fold in cross_validation.get("folds", [])],
        }
    out["snapshot"] = {
        "kind": "trimmed committed copy of a pipeline report",
        "source_report": str(source),
        "source_report_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "note": "Values copied verbatim; per-field lists, confusion matrices and prediction artifacts are only in the source.",
    }
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--asset-root", type=Path, default=Path(os.environ.get("AGRIFM_ASSET_ROOT", "D:/AgriFM-assets")))
    args = parser.parse_args()
    evaluations = args.asset_root / "evaluations"
    for relative in SOURCES:
        source = evaluations / relative
        if not source.is_file():
            print(f"missing (skipped): {source}")
            continue
        target = SNAPSHOT_DIR / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        report = json.loads(source.read_text(encoding="utf-8"))
        if relative.startswith("phase5-study-schema/"):
            # Crop-schema reports are already compact: copy verbatim and record the source hash.
            snapshot = {**report, "snapshot": {"kind": "verbatim committed copy of a pipeline report",
                                               "source_report": str(source),
                                               "source_report_sha256": hashlib.sha256(source.read_bytes()).hexdigest()}}
        else:
            snapshot = trim(report, source)
        target.write_text(json.dumps(snapshot, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"wrote {target.relative_to(ROOT)} ({target.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
