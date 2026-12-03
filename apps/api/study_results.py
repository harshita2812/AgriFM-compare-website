"""Model results for saved comparison setups, read from the crop-schema evaluation reports.

Source: ``ml/pipeline/run_study_schema_probe.py`` (AgriFieldNet labels remapped to the study crops).
Reports are read from ``AGRIFM_ASSET_ROOT/evaluations/phase5-study-schema`` or, without the asset
drive, from the committed copies in ``reports/evaluation/snapshots/phase5-study-schema``.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
REPORT_GLOB = "study_schema_*_report.json"
APP_TO_REPORT_MODEL = {"prithvi": "prithvi", "resnet": "resnet50"}
NOT_RUN = {
    "satmae": "Not run: no SatMAE adapter (group-channel ViT band grouping not reconciled with AgriFieldNet bands).",
    "croma": "Not run: no CROMA adapter, and AgriFieldNet has no Sentinel-1 SAR for CROMA's radar/optical encoder.",
}
_CACHE: dict[str, Any] = {"key": None, "reports": {}}


def _report_dir() -> Path | None:
    override = os.environ.get("AGRIFM_STUDY_RESULTS_DIR")
    if override == "none":  # used by the integration tests that exercise the no-results path
        return None
    if override:
        candidate = Path(override).expanduser()
        return candidate if candidate.is_dir() and any(candidate.glob(REPORT_GLOB)) else None
    asset_root = Path(os.environ.get("AGRIFM_ASSET_ROOT", ROOT)).expanduser()
    for candidate in (asset_root / "evaluations" / "phase5-study-schema",
                      ROOT / "reports" / "evaluation" / "snapshots" / "phase5-study-schema"):
        if candidate.is_dir() and any(candidate.glob(REPORT_GLOB)):
            return candidate
    return None


def load_reports() -> dict[str, dict[str, Any]]:
    directory = _report_dir()
    if directory is None:
        return {}
    paths = sorted(directory.glob(REPORT_GLOB))
    key = tuple((str(path), path.stat().st_mtime) for path in paths)
    if _CACHE["key"] != key:
        reports = {}
        for path in paths:
            try:
                report = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            reports[report.get("model")] = {**report, "report_path": str(path)}
        _CACHE.update(key=key, reports=reports)
    return _CACHE["reports"]


def available() -> bool:
    return bool(load_reports())


def run_id() -> str | None:
    reports = load_reports()
    return next(iter(reports.values())).get("run_id") if reports else None


def scope_text(crop: str | None = None) -> str:
    reports = load_reports()
    if not reports:
        return ""
    any_report = next(iter(reports.values()))
    cotton = " Cotton has no labels in AgriFieldNet, so Cotton metrics cannot be computed." if crop == "Cotton" else ""
    return (f"Evaluated on AgriFieldNet ground truth remapped to the study crops (Wheat, Rice, Sugarcane, Maize, other): "
            f"{any_report.get('sample_pixels'):,} labelled pixels from {any_report.get('sample_fields'):,} fields, "
            f"grouped field-ID 5-fold CV, run {str(any_report.get('run_id'))[:8]}. AgriFieldNet covers Uttar Pradesh, "
            f"Rajasthan, Odisha and Bihar, so values are not specific to the selected region.{cotton}")


def model_results(model_ids: list[str], crop: str, models: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """F1/IoU for the selected crop (percent), overall accuracy (percent), kappa, ms per tile."""
    reports = load_reports()
    catalog = {model["id"]: model for model in models}
    results = []
    for model_id in model_ids:
        model = catalog[model_id]
        report = reports.get(APP_TO_REPORT_MODEL.get(model_id, ""))
        entry = {"model_id": model_id, "model_name": model["name"], "color": model["color"],
                 "accuracy": None, "f1": None, "iou": None, "kappa": None, "latency": None, "is_demo": False}
        if report is None:
            entry["status_note"] = NOT_RUN.get(model_id, "No evaluation report for this model.")
            results.append(entry)
            continue
        metrics = report["metrics"]
        crop_metrics = metrics["per_class"].get(crop) or {}
        intervals = report.get("confidence_intervals", {})
        entry.update({
            "accuracy": round(metrics["overall_accuracy"] * 100, 1),
            "kappa": round(metrics["kappa"], 3),
            "latency": report.get("inference_ms_per_tile"),
            "run_id": report.get("run_id"),
            "report_path": report.get("report_path"),
        })
        if crop_metrics.get("support"):
            entry["f1"] = round(crop_metrics["f1"] * 100, 1)
            entry["iou"] = round(crop_metrics["iou"] * 100, 1)
            ci = intervals.get(f"f1:{crop}")
            if ci:
                entry["f1_ci"] = [round(ci["lower"] * 100, 1), round(ci["upper"] * 100, 1)]
            entry["support_pixels"] = crop_metrics["support"]
        else:
            entry["status_note"] = crop_metrics.get("note") or f"No {crop} labels in the evaluation data."
        results.append(entry)
    return results
