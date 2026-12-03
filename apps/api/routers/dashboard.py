"""Overview dashboard endpoints. Every value is read from report files, the database, or cached Open-Meteo data."""
from __future__ import annotations

import json
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from apps.api import main as core
from apps.api.asset_inventory import build_readiness
from apps.api.db import connect
from apps.api.routers.evaluations import _asset_root, _read_report, build_comparison, evaluation_source
from ml.pipeline.acquire_agrifieldnet import EXPECTED_CLASSES

router = APIRouter()

REGION_NAMES = {region["id"]: region["name"] for region in core.REGIONS}
SHORT_LABELS = {"random_forest": "Spectral RF", "spectral": "Spectral linear", "resnet50": "ResNet-50", "prithvi": "Prithvi-EO-2.0", "satmae": "SatMAE", "croma": "CROMA"}
def _short_label(row: dict[str, Any]) -> str:
    if str(row.get("method", "")).startswith("random forest"):
        return SHORT_LABELS["random_forest"]
    return SHORT_LABELS.get(row.get("model"), row["model_name"])


SCOPE_LABEL = "AgriFieldNet 13-class baseline, not the six-class study"
REFERENCE_PREVIOUS_RUN = "d998d050-20f4-4a42-8c8b-48b7890b3b82"
SEEDED_EXAMPLE_RUN_PREFIX = "seed-"
WEATHER_METRICS = {
    "temperature": {"field": "temperature_2m_max", "label": "Max temperature", "unit": "°C"},
    "rainfall": {"field": "precipitation_sum", "label": "Rainfall", "unit": "mm"},
}


def _cv_baselines(evaluations_dir: Path | None) -> list[tuple[Path, dict[str, Any]]]:
    if evaluations_dir is None or not evaluations_dir.is_dir():
        return []
    reports = []
    for path in sorted(evaluations_dir.glob("*/agrifieldnet_spectral_rf_report.json")):
        report = _read_report(path)
        if report and report.get("evaluation_status") == "CROSS_VALIDATED_BASELINE":
            reports.append((path, report))
    return sorted(reports, key=lambda item: -(item[1].get("cross_validation_sample_count") or 0))


def _folds(report: dict[str, Any], key: str) -> list[float]:
    return [fold[key] for fold in (report.get("cross_validation") or {}).get("folds", []) if fold.get(key) is not None]


def _summary(report: dict[str, Any], key: str) -> dict[str, Any]:
    cross_validation = report.get("cross_validation") or {}
    summary = (cross_validation.get("summary") or {}).get(key) or {}
    interval = ((cross_validation.get("field_bootstrap") or {}).get("confidence_intervals") or {}).get(key) or {}
    return {"mean": summary.get("mean"), "std": summary.get("std"),
            "ci_lower": interval.get("lower"), "ci_upper": interval.get("upper")}


def _kpis(latest: dict[str, Any], previous: dict[str, Any] | None) -> list[dict[str, Any]]:
    def metric_kpi(kpi_id: str, title: str, key: str, display: str) -> dict[str, Any]:
        value = _summary(latest, key)
        prev = _summary(previous, key)["mean"] if previous else None
        delta = value["mean"] - prev if (prev is not None and value["mean"] is not None) else None
        return {
            "id": kpi_id, "title": title, "metric": key, "display": display,
            "value": value["mean"], "std": value["std"], "ci_lower": value["ci_lower"], "ci_upper": value["ci_upper"],
            "delta": delta, "delta_basis": f"vs run {previous['run_id'][:8]} ({previous.get('cross_validation_sample_count'):,} px)" if delta is not None else None,
            "sparkline": _folds(latest, key), "sparkline_basis": "per-fold value (5 grouped field-ID folds)",
        }

    fields_now = latest.get("cross_validation_field_count")
    fields_prev = previous.get("cross_validation_field_count") if previous else None
    return [
        metric_kpi("accuracy", "Best Overall Accuracy", "overall_accuracy", "percent"),
        metric_kpi("macro_f1", "Present-class Macro-F1", "macro_f1_present", "decimal"),
        {
            "id": "fields", "title": "Labelled Fields", "metric": "cross_validation_field_count", "display": "integer",
            "value": fields_now, "subtitle": f"{latest.get('cross_validation_sample_count'):,} sampled pixels",
            "delta": (fields_now - fields_prev) if (fields_now is not None and fields_prev is not None) else None,
            "delta_basis": f"vs run {previous['run_id'][:8]}" if fields_prev is not None else None,
            "sparkline": _folds(latest, "test_field_count"), "sparkline_basis": "test fields per fold",
        },
        {**metric_kpi("miou", "mIoU", "mIoU", "decimal"), "gauge": {"min": 0, "max": 1}},
    ]


def _crop_share(report: dict[str, Any]) -> dict[str, Any]:
    totals: dict[str, int] = {}
    for fold in (report.get("cross_validation") or {}).get("folds", []):
        for class_id, support in (fold.get("per_class_support_all_13") or {}).items():
            totals[class_id] = totals.get(class_id, 0) + int(support)
    total = sum(totals.values())
    if not total:
        return {"status": "NO_DATA", "segments": []}
    ranked = sorted(totals.items(), key=lambda item: -item[1])
    groups = [(EXPECTED_CLASSES.get(int(class_id), f"Class {class_id}"), count) for class_id, count in ranked[:3]]
    other = sum(count for _, count in ranked[3:])
    if other:
        groups.append(("Other", other))
    # Largest-remainder rounding so the displayed integer percentages sum to exactly 100.
    raw = [count * 100 / total for _, count in groups]
    floors = [int(value) for value in raw]
    for index in sorted(range(len(raw)), key=lambda i: -(raw[i] - floors[i]))[: 100 - sum(floors)]:
        floors[index] += 1
    return {
        "status": "AVAILABLE",
        "basis": "share of labelled sampled pixels (held-out support summed over the 5 folds)",
        "total_pixels": total,
        "other_class_count": max(0, len(ranked) - 3),
        "run_id": report.get("run_id"),
        "segments": [{"label": label, "count": count, "percent": percent, "share": count / total}
                     for (label, count), percent in zip(groups, floors)],
    }


def _parse_date(value: Any) -> str | None:
    if not value:
        return None
    text = str(value).replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:  # the database stores UTC without an offset
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat()


def _activity(comparison: dict[str, Any], baselines: list[tuple[Path, dict[str, Any]]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for row in comparison.get("rows", []) + comparison.get("reference_rows", []):
        report = _read_report(Path(row["report_path"])) or {}
        is_rf = str(row.get("method", "")).startswith("random forest")
        pixels = row.get("sample_pixel_count")
        rows.append({
            "item": f"{_short_label(row)}" + (f" ({pixels // 1000}k px)" if is_rf and pixels else ""),
            "task": "CV baseline" if is_rf else "Linear probe",
            "status": "Blocked" if row["status"] == "BLOCKED" else "Completed",
            "date": _parse_date(report.get("completed_at")), "source": "report", "id": row.get("run_id"),
        })
    with closing(connect()) as conn:
        asset_jobs: dict[str, Any] = {}
        for job in conn.execute("SELECT * FROM ingestion_jobs ORDER BY created_at DESC LIMIT 100").fetchall():
            status = {"ready": "Completed", "running": "Active", "queued": "Pending"}.get(job["status"], "Blocked")
            source_id = str(job["source_id"])
            if source_id.startswith("asset-"):
                # Pinned assets are verified once per region at start-up; summarise the batch in one row.
                asset_jobs.setdefault(source_id, (status, job))
                continue
            rows.append({"item": REGION_NAMES.get(job['region_id'], job['region_id']).replace("Western Uttar Pradesh", "W. Uttar Pradesh") if job['region_id'] else "All regions",
                         "task": "Weather data", "status": status,
                         "date": _parse_date(job["completed_at"] or job["created_at"]), "source": "ingestion_jobs", "id": job["id"]})
        if asset_jobs:
            statuses = {status for status, _ in asset_jobs.values()}
            latest_job = max((job for _, job in asset_jobs.values()), key=lambda job: str(job["completed_at"] or job["created_at"]))
            rows.append({"item": f"Assets ({len(asset_jobs)})", "task": "SHA-256",
                         "status": "Completed" if statuses == {"Completed"} else "Blocked",
                         "date": _parse_date(latest_job["completed_at"] or latest_job["created_at"]),
                         "source": "ingestion_jobs", "id": "pinned-assets",
                         "detail": ", ".join(sorted(source_id[len("asset-"):] for source_id in asset_jobs))})
        for job in conn.execute("SELECT * FROM evaluation_jobs ORDER BY created_at DESC LIMIT 20").fetchall():
            status = {"completed": "Completed", "running": "Active", "queued": "Pending", "pending": "Pending"}.get(job["status"], "Blocked")
            rows.append({"item": f"Job {job['id'][:8]}", "task": "Readiness", "status": status,
                         "date": _parse_date(job["created_at"]), "source": "evaluation_jobs", "id": job["id"]})
        for run in conn.execute("SELECT * FROM runs ORDER BY created_at DESC LIMIT 20").fetchall():
            if str(run["id"]).startswith(SEEDED_EXAMPLE_RUN_PREFIX):
                continue  # seeded example setup, not a user action
            rows.append({"item": REGION_NAMES.get(run['region_id'], run['region_id']).replace("Western Uttar Pradesh", "W. Uttar Pradesh"),
                         "task": f"{run['crop']} setup",
                         "status": "Blocked", "date": _parse_date(run["created_at"]), "source": "runs", "id": run["id"]})
    rows = [row for row in rows if row["date"]]
    rows.sort(key=lambda row: row["date"], reverse=True)
    return rows[:8]


def _readiness_ring() -> dict[str, Any]:
    readiness = build_readiness(core.MODELS, core.REGIONS, core.CROPS)
    components = [component for item in readiness["items"] for component in item["components"].values()]
    present = sum(1 for component in components if component.get("status") == "present")
    hashed = [component for item in readiness["items"] for component in item["components"].values() if component.get("hash_verified") is not None]
    return {
        "percent": round(100 * present / len(components)) if components else 0,
        "present": present, "total": len(components),
        "items": len(readiness["items"]),
        "components_per_item": len(components) // len(readiness["items"]) if readiness["items"] else 0,
        "hash_checked": len(hashed), "hash_verified": sum(1 for component in hashed if component.get("hash_verified") is True),
        "basis": "share of planned six-class prerequisites (model × region × crop × component) that are present and verified",
    }


@router.get("/api/dashboard/overview")
def get_dashboard_overview(region_id: str = Query(default="punjab")) -> dict[str, Any]:
    core.get_region_or_404(region_id)
    asset_root = _asset_root()
    evaluations_dir, source = evaluation_source(asset_root)
    baselines = _cv_baselines(evaluations_dir)
    comparison = build_comparison(asset_root, use_snapshots=True)
    latest = baselines[0][1] if baselines else None
    previous = next((report for _, report in baselines if report.get("run_id") == REFERENCE_PREVIOUS_RUN), None)
    if previous is None and len(baselines) > 1:
        previous = baselines[1][1]
    if latest is not None and previous is not None and previous.get("run_id") == latest.get("run_id"):
        previous = None
    top_runs = sorted(
        ({"label": row["model_name"], "short_label": _short_label(row),
          "value": row["metrics"]["macro_f1_present"]["mean"],
          "ci_lower": row["metrics"]["macro_f1_present"]["ci_lower"], "ci_upper": row["metrics"]["macro_f1_present"]["ci_upper"],
          "run_id": row["run_id"], "sample_pixels": row["sample_pixel_count"]}
         for row in comparison.get("rows", []) if row["status"] == "MEASURED" and row.get("metrics")),
        key=lambda item: -item["value"],
    )
    return {
        "scope_label": SCOPE_LABEL,
        "data_source": source,
        "kpi_run": {
            "run_id": latest.get("run_id"), "sample_pixels": latest.get("cross_validation_sample_count"),
            "fields": latest.get("cross_validation_field_count"), "label": "Spectral Random Forest · all-tile reference run",
            "report_path": str(baselines[0][0]),
        } if latest else None,
        "kpis": _kpis(latest, previous) if latest else [],
        "readiness": _readiness_ring(),
        "crop_share": _crop_share(latest) if latest else {"status": "NO_DATA", "segments": []},
        "top_runs": {"metric": "macro_f1_present", "metric_label": "present-class macro F1",
                     "sample_pixels": top_runs[0]["sample_pixels"] if top_runs else None, "items": top_runs[:3],
                     "probe_run_id": comparison.get("probe_run_id")},
        "activity": _activity(comparison, baselines),
        "regions": [{"id": region["id"], "name": region["name"], "lat": region["lat"], "lon": region["lon"],
                     "selected": region["id"] == region_id} for region in core.REGIONS],
        "region_basis": "reference centre points from the regions table, not approved AOIs; equal bubble size (no per-region labelled coverage exists)",
        "selected_region": region_id,
    }


def _weather_series(asset: dict[str, Any], metric: str) -> dict[str, Any]:
    spec = WEATHER_METRICS[metric]
    daily = asset.get("daily") or {}
    dates = daily.get("time") or []
    values = daily.get(spec["field"]) or []
    today = date.today()
    observed = [(d, v) for d, v in zip(dates, values) if v is not None and date.fromisoformat(d) <= today]
    current = observed[-30:]
    previous = observed[-60:-30]
    return {
        "metric": metric, "label": spec["label"], "unit": spec["unit"],
        "current": [{"day": index + 1, "date": d, "value": v} for index, (d, v) in enumerate(current)],
        "previous": [{"day": index + 1, "date": d, "value": v} for index, (d, v) in enumerate(previous)],
        "current_label": "Last 30 days", "previous_label": "Previous 30 days",
    }


@router.get("/api/dashboard/weather-trend")
def get_weather_trend(region_id: str = Query(default="punjab"), metric: str = Query(default="temperature")) -> dict[str, Any]:
    region = core.get_region_or_404(region_id)
    if metric not in WEATHER_METRICS:
        raise HTTPException(status_code=422, detail=f"metric must be one of {sorted(WEATHER_METRICS)}")
    with closing(connect()) as conn:
        row = conn.execute(
            """SELECT * FROM data_assets WHERE region_id = ? AND asset_type = 'weather_history' AND status = 'ready'
               ORDER BY fetched_at DESC LIMIT 1""", (region_id,)).fetchone()
    if not row:
        return {"status": "NOT_CACHED", "region_id": region_id, "region_name": region["name"], "metric": metric,
                "message": "No cached Open-Meteo history for this region yet."}
    asset = json.loads(row["payload_json"])
    return {"status": "AVAILABLE", "region_id": region_id, "region_name": region["name"], "asset_id": row["id"],
            "fetched_at": asset.get("fetched_at"), "source": "Open-Meteo Forecast API (past_days)",
            **_weather_series(asset, metric)}


class WeatherHistoryRequest(BaseModel):
    region_id: str
    past_days: int = Field(default=61, ge=31, le=92)


@router.post("/api/data/weather/history/refresh")
def refresh_weather_history(request: WeatherHistoryRequest) -> dict[str, Any]:
    return core.refresh_weather(request.region_id, forecast_days=1, past_days=request.past_days)
