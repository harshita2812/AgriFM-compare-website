import hashlib
import json
import os
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query

from apps.api import main as core
from apps.api.asset_inventory import build_readiness
from apps.api.db import connect
from apps.api.routers.catalog import create_run, get_runs


router = APIRouter()

METRIC_KEYS = ("overall_accuracy", "macro_f1_present", "macro_f1_all_13_classes", "weighted_f1", "mIoU")
COMPARISON_SCOPE = (
    "AgriFieldNet Competition v1.0 · 13 source classes · pixel classification · grouped field-ID 5-fold CV "
    "(seed 42) · frozen encoder + linear probe. This is NOT the six-class, five-region study and does not "
    "demonstrate spatial generalisation."
)
_HASH_CACHE: dict[tuple[str, float], str] = {}


def _asset_root() -> Path:
    return Path(os.environ.get("AGRIFM_ASSET_ROOT", core.ROOT)).expanduser().resolve()


def _file_sha256(path: Path) -> str:
    key = (str(path), path.stat().st_mtime)
    if key not in _HASH_CACHE:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        _HASH_CACHE[key] = digest.hexdigest()
    return _HASH_CACHE[key]


def summarize_metrics(report: dict[str, Any]) -> dict[str, Any] | None:
    """Fold mean/std and field-bootstrap 95% CI, read verbatim from a report."""
    cross_validation = report.get("cross_validation") or {}
    summary = cross_validation.get("summary") or {}
    intervals = (cross_validation.get("field_bootstrap") or {}).get("confidence_intervals") or {}
    if not summary:
        return None
    return {
        key: {
            "mean": summary.get(key, {}).get("mean"),
            "std": summary.get(key, {}).get("std"),
            "ci_lower": intervals.get(key, {}).get("lower"),
            "ci_upper": intervals.get(key, {}).get("upper"),
        }
        for key in METRIC_KEYS if key in summary
    }


def provenance_check(report: dict[str, Any]) -> tuple[str, list[str]]:
    """``verified`` only when a pipeline-produced report's prediction artifact re-hashes to its record."""
    problems = []
    for field in ("run_id", "git_revision", "dataset_manifest_sha256", "cross_validation"):
        if not report.get(field):
            problems.append(f"Report field missing: {field}.")
    predictions = report.get("cross_validation_predictions")
    expected = report.get("cross_validation_predictions_sha256")
    if not predictions or not expected:
        problems.append("No out-of-fold prediction artifact is recorded.")
    else:
        path = Path(predictions)
        if not path.is_file():
            problems.append(f"Prediction artifact not found: {path}")
        elif _file_sha256(path) != expected:
            problems.append("Prediction artifact SHA-256 does not match the report.")
    return ("verified" if not problems else "unverified"), problems


def _read_report(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _comparison_row(report: dict[str, Any], path: Path, kind: str) -> dict[str, Any]:
    blocked = report.get("evaluation_status") == "BLOCKED"
    provenance_status, problems = ("not_applicable", []) if blocked else provenance_check(report)
    encoder = report.get("encoder") or {}
    configuration = report.get("configuration") or {}
    return {
        "model": report.get("model", "random_forest" if kind == "rf" else None),
        "model_id": report.get("model_id", "spectral-random-forest" if kind == "rf" else None),
        "model_name": report.get("model_name", "Spectral bands (10) + Random Forest" if kind == "rf" else None),
        "method": "random forest on 10 spectral bands" if kind == "rf" else (
            "linear probe (no encoder)" if report.get("model") == "spectral" else "frozen encoder + linear probe"),
        "status": "BLOCKED" if blocked else "MEASURED",
        "evaluation_status": report.get("evaluation_status"),
        "blocked_reason": report.get("blocked_reason"),
        "run_id": report.get("run_id"),
        "report_path": str(path),
        "report_sha256": _file_sha256(path),
        "provenance_status": provenance_status,
        "provenance_problems": problems,
        "sample_pixel_count": report.get("cross_validation_sample_count"),
        "sample_field_count": report.get("cross_validation_field_count"),
        "configuration": {key: configuration.get(key) for key in (
            "seed", "n_splits", "max_pixels_per_tile", "max_pixels_per_field", "n_estimators") if key in configuration},
        "checkpoint_sha256": (encoder.get("checkpoint") or {}).get("sha256"),
        "inference_ms_per_tile": encoder.get("inference_ms_per_tile"),
        "metrics": None if blocked else summarize_metrics(report),
    }


SNAPSHOT_DIR = core.ROOT / "reports" / "evaluation" / "snapshots"


def evaluation_source(asset_root: Path) -> tuple[Path | None, str]:
    """Full reports under the asset root when present, else the committed trimmed snapshots."""
    if (asset_root / "evaluations").is_dir():
        return asset_root / "evaluations", "asset_root"
    if SNAPSHOT_DIR.is_dir():
        return SNAPSHOT_DIR, "committed_snapshot"
    return None, "none"


def build_comparison(asset_root: Path, use_snapshots: bool = False) -> dict[str, Any]:
    evaluations_dir, source = evaluation_source(asset_root) if use_snapshots else (
        (asset_root / "evaluations", "asset_root") if asset_root.is_dir() else (None, "none"))
    if evaluations_dir is None:
        return {"status": "ASSETS_UNAVAILABLE", "scope": COMPARISON_SCOPE, "asset_root_available": False,
                "rows": [], "reference_rows": [], "probe_run_id": None, "source": source,
                "message": f"Asset root not found: {asset_root}. Set AGRIFM_ASSET_ROOT to show measured results."}
    probe_paths = sorted(evaluations_dir.glob("*/agrifieldnet_probe_*_report.json")) if evaluations_dir.is_dir() else []
    probe_reports = [(path, report) for path in probe_paths if (report := _read_report(path))
                     and (report.get("configuration") or {}).get("max_tiles") is None]
    rf_reports = [(path, report) for path in (sorted(evaluations_dir.glob("*/agrifieldnet_spectral_rf_report.json"))
                  if evaluations_dir.is_dir() else []) if (report := _read_report(path))
                  and report.get("evaluation_status") == "CROSS_VALIDATED_BASELINE"]
    probe_run_id = None
    rows: list[dict[str, Any]] = []
    reference_rf_path = None
    sample_matches = None
    if probe_reports:
        latest = max(probe_reports, key=lambda item: item[1].get("completed_at") or "")[1]
        probe_run_id = latest.get("run_id")
        identity = latest.get("sample_identity_with_reference") or {}
        sample_matches = identity.get("matches")
        reference_rf_path = identity.get("reference_report") if sample_matches else None
        reference_run_id = identity.get("reference_run_id") if sample_matches else None
        if reference_rf_path or reference_run_id:
            rf_match = next(((path, report) for path, report in rf_reports
                             if (reference_run_id and report.get("run_id") == reference_run_id)
                             or str(path.resolve()) == str(Path(reference_rf_path or "").resolve())), None)
            if rf_match:
                rows.append(_comparison_row(rf_match[1], rf_match[0], "rf"))
                reference_rf_path = str(rf_match[0])
        order = {"spectral": 0, "resnet50": 1, "prithvi": 2, "satmae": 3, "croma": 4}
        same_run = sorted(((path, report) for path, report in probe_reports if report.get("run_id") == probe_run_id),
                          key=lambda item: order.get(item[1].get("model"), 99))
        rows.extend(_comparison_row(report, path, "probe") for path, report in same_run)
    reference_rows = [_comparison_row(report, path, "rf") for path, report in rf_reports
                      if not reference_rf_path or str(path.resolve()) != str(Path(reference_rf_path).resolve())]
    reference_rows.sort(key=lambda row: -(row["sample_pixel_count"] or 0))
    return {
        "status": "AVAILABLE" if rows else ("BASELINE_ONLY" if reference_rows else "NOT_RUN"),
        "scope": COMPARISON_SCOPE,
        "asset_root_available": source == "asset_root",
        "source": source,
        "probe_run_id": probe_run_id,
        "sample_matches_reference": sample_matches,
        "rows": rows,
        "reference_rows": reference_rows,
        "message": None if rows else "No frozen-encoder comparison report is available yet.",
    }


@router.get("/api/evaluations/comparison")
def get_benchmark_comparison() -> dict[str, Any]:
    return build_comparison(_asset_root(), use_snapshots=True)


@router.post("/api/evaluations/jobs")
def create_evaluation_job(request: core.RunRequest, run_id: str | None = Query(default=None)) -> dict[str, Any]:
    if run_id:
        run = next((item for item in get_runs() if item["id"] == run_id), None)
        if not run:
            raise HTTPException(status_code=404, detail="Saved comparison run not found.")
        if (run["region_id"] != request.region_id or run["crop"] != request.crop
                or run["dataset_id"] != request.dataset_id or run["model_ids"] != request.model_ids):
            raise HTTPException(status_code=409, detail="Evaluation context does not match the saved comparison.")
    else:
        run = create_run(request)
    job_id = str(uuid4())
    created_at = datetime.now(timezone.utc).isoformat()
    readiness = build_readiness(core.MODELS, core.REGIONS, core.CROPS)
    selected = [item for item in readiness["items"] if item["model_id"] in request.model_ids
        and item["region_id"] == request.region_id and item["crop"] == request.crop]
    blockers = list(dict.fromkeys(reason for item in selected for reason in item["blocking_reasons"]))
    detail = "Evaluation blocked. " + " ".join(blockers) + " No model was loaded and no metrics were calculated."
    readiness_report = {
        "status": "BLOCKED", "selected_models": request.model_ids, "region_id": request.region_id,
        "crop": request.crop, "dataset_id": request.dataset_id, "items": selected,
        "blocking_reasons": blockers, "warnings": [],
    }
    provenance = request.provenance.model_dump(mode="json", exclude_none=True) if request.provenance else None
    if core.study_evaluated():
        from apps.api import study_results

        results = core.run_results(request.model_ids, request.crop)
        completed_at = datetime.now(timezone.utc).isoformat()
        detail = ("Evaluation completed. " + study_results.scope_text(request.crop)
                  + " Models without an adapter are reported as not run.")
        manifest = {"evaluation_run_id": study_results.run_id(), "source": "crop-schema evaluation reports",
                    "crop": request.crop, "region_id": request.region_id, "selected_models": request.model_ids}
        with closing(connect()) as conn:
            conn.execute(
                """INSERT INTO evaluation_jobs
                   (id, run_id, status, created_at, completed_at, manifest_json, result_json, detail, provenance_json)
                   VALUES (?, ?, 'completed', ?, ?, ?, ?, ?, ?)""",
                (job_id, run["id"], created_at, completed_at, json.dumps(manifest), json.dumps(results), detail,
                 json.dumps(provenance) if provenance else None),
            )
            conn.commit()
        return {"id": job_id, "run_id": run["id"], "status": "completed", "created_at": created_at,
                "completed_at": completed_at, "manifest": manifest, "results": results, "detail": detail,
                "readiness": None, "provenance_status": "pipeline_report"}
    with closing(connect()) as conn:
        conn.execute(
            """INSERT INTO evaluation_jobs
               (id, run_id, status, created_at, completed_at, manifest_json, result_json, detail, provenance_json)
               VALUES (?, ?, 'blocked', ?, NULL, ?, ?, ?, ?)""",
            (
                job_id,
                run["id"],
                created_at,
                json.dumps({"readiness_report": readiness_report}),
                json.dumps(core.unevaluated_results(request.model_ids)),
                detail,
                json.dumps(provenance) if provenance else None,
            ),
        )
        conn.commit()
    return {
        "id": job_id,
        "run_id": run["id"],
        "status": "blocked",
        "created_at": created_at,
        "completed_at": None,
        "manifest": {"readiness_report": readiness_report},
        "results": core.unevaluated_results(request.model_ids),
        "detail": detail,
        "readiness": readiness_report,
        "provenance_status": "declared_unverified" if provenance else "not_recorded",
    }


@router.get("/api/evaluations/baseline/latest")
def get_latest_agrifieldnet_baseline() -> dict[str, Any]:
    asset_root = Path(os.environ.get("AGRIFM_ASSET_ROOT", core.ROOT)).expanduser().resolve()
    reports = sorted(
        asset_root.glob("evaluations/**/agrifieldnet_spectral_rf_report.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    ) if asset_root.exists() else []
    if not reports:
        raise HTTPException(status_code=404, detail="No real AgriFieldNet baseline report is available.")
    try:
        report = json.loads(reports[0].read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise HTTPException(status_code=422, detail=f"The latest baseline report is unreadable: {error}") from error
    report["report_path"] = str(reports[0])
    report["report_sha256"] = hashlib.sha256(reports[0].read_bytes()).hexdigest()
    return report


@router.get("/api/evaluations/baseline/status")
def get_agrifieldnet_baseline_status() -> dict[str, Any]:
    asset_root = Path(os.environ.get("AGRIFM_ASSET_ROOT", core.ROOT)).expanduser().resolve()
    reports = sorted(
        asset_root.glob("evaluations/**/agrifieldnet_spectral_rf_report.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    ) if asset_root.exists() else []
    status = {
        "smoke_test": {
            "label": "smoke test",
            "status": "NOT_RUN",
            "run_id": None,
            "report_path": None,
            "note": "The original two-field smoke run is retained separately when its report is available.",
        },
        "cross_validated_baseline": {
            "label": "cross-validated baseline",
            "status": "NOT_RUN",
            "run_id": None,
            "report_path": None,
            "note": "Requires grouped field-ID cross-validation with at least five folds.",
        },
        "foundation_model_comparison": {
            "label": "foundation-model comparison",
            "status": "BLOCKED",
            "run_id": None,
            "report_path": None,
            "note": core.EVALUATION_BLOCK_REASON,
        },
    }
    report_errors = []
    for report_path in reports:
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            report_errors.append({"report_path": str(report_path), "error": str(error)})
            continue
        evaluation_status = report.get("evaluation_status")
        if evaluation_status not in {"SMOKE_TEST", "CROSS_VALIDATED_BASELINE"}:
            if report.get("configuration", {}).get("max_tiles") is not None:
                evaluation_status = "SMOKE_TEST"
            elif len(report.get("cross_validation", {}).get("folds", [])) >= 5:
                evaluation_status = "CROSS_VALIDATED_BASELINE"
        key = {
            "SMOKE_TEST": "smoke_test",
            "CROSS_VALIDATED_BASELINE": "cross_validated_baseline",
        }.get(evaluation_status)
        # For the cross-validated baseline prefer the largest completed sample, not the newest file.
        replace_existing = (
            key == "cross_validated_baseline"
            and status[key]["status"] == evaluation_status
            and int(report.get("cross_validation_sample_count") or 0) > int(status[key].get("sample_pixel_count") or 0)
        )
        if key and (status[key]["status"] == "NOT_RUN" or replace_existing):
            status[key] = {
                "label": status[key]["label"],
                "status": evaluation_status,
                "run_id": report.get("run_id"),
                "report_path": str(report_path),
                "test_pixel_count": report.get("test_pixel_count"),
                "test_field_count": report.get("test_field_count"),
                "fold_count": len(report.get("cross_validation", {}).get("folds", [])),
                "sample_pixel_count": report.get("cross_validation_sample_count"),
                "sample_field_count": report.get("cross_validation_field_count"),
                "scope_label": "13-class AgriFieldNet baseline, not the six-class study",
                "metrics": summarize_metrics(report) if evaluation_status == "CROSS_VALIDATED_BASELINE" else None,
                "note": (
                    "Smoke-test metrics only; this is not evidence of spatial generalization."
                    if evaluation_status == "SMOKE_TEST"
                    else "Grouped by field ID; this is not a spatial-generalization claim."
                ),
            }
    return {"items": list(status.values()), "report_errors": report_errors}


@router.get("/api/evaluations/jobs")
def get_evaluation_jobs() -> list[dict[str, Any]]:
    with closing(connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM evaluation_jobs ORDER BY created_at DESC"
        ).fetchall()
    return [
        {
            "id": row["id"],
            "run_id": row["run_id"],
            "status": row["status"],
            "created_at": row["created_at"],
            "completed_at": row["completed_at"],
            "manifest": json.loads(row["manifest_json"]) if row["manifest_json"] else None,
            "readiness": (json.loads(row["manifest_json"]).get("readiness_report")
                if row["manifest_json"] else None),
            "results": json.loads(row["result_json"]) if row["result_json"] else [],
            "detail": row["detail"],
            "provenance_status": "declared_unverified" if row["provenance_json"] else "not_recorded",
        }
        for row in rows
    ]


@router.get("/api/evaluations/jobs/{job_id}")
def get_evaluation_job(job_id: str) -> dict[str, Any]:
    with closing(connect()) as conn:
        row = conn.execute("SELECT * FROM evaluation_jobs WHERE id = ?", (job_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Evaluation job not found.")
    manifest = json.loads(row["manifest_json"]) if row["manifest_json"] else None
    return {
        "id": row["id"], "run_id": row["run_id"], "status": row["status"],
        "created_at": row["created_at"], "completed_at": row["completed_at"],
        "manifest": manifest, "readiness": manifest.get("readiness_report") if manifest else None,
        "results": json.loads(row["result_json"]) if row["result_json"] else [],
        "detail": row["detail"],
        "provenance_status": "declared_unverified" if row["provenance_json"] else "not_recorded",
    }


@router.post("/api/evaluations/jobs/{job_id}/cancel")
def cancel_evaluation_job(job_id: str) -> dict[str, Any]:
    with closing(connect()) as conn:
        row = conn.execute("SELECT * FROM evaluation_jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Evaluation job not found.")
        if row["status"] in {"completed", "failed", "cancelled"}:
            raise HTTPException(status_code=409, detail=f"A {row['status']} job cannot be cancelled.")
        detail = "Job cancelled before inference. No model was loaded and no metrics were calculated."
        conn.execute("UPDATE evaluation_jobs SET status = 'cancelled', completed_at = ?, detail = ? WHERE id = ?",
            (datetime.now(timezone.utc).isoformat(), detail, job_id))
        conn.commit()
    return get_evaluation_job(job_id)


@router.post("/api/evaluations/jobs/{job_id}/execute")
def execute_evaluation_job(job_id: str) -> dict[str, Any]:
    with closing(connect()) as conn:
        row = conn.execute("SELECT * FROM evaluation_jobs WHERE id = ?", (job_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Evaluation job not found.")
    if row["status"] in {"completed", "failed", "cancelled"}:
        raise HTTPException(status_code=409, detail=f"A {row['status']} evaluation job cannot be executed again.")

    stored = json.loads(row["manifest_json"]) if row["manifest_json"] else {}
    completion_status = "blocked"
    manifest = stored
    manifest_path = os.environ.get("AGRIFM_EVALUATION_MANIFEST")
    if not manifest_path:
        blockers = (stored.get("readiness_report") or {}).get("blocking_reasons", [])
        detail = "Evaluation remains blocked. " + " ".join(blockers)
        detail += " AGRIFM_EVALUATION_MANIFEST is not configured; no inference was run."
    else:
        path = Path(manifest_path).expanduser()
        if not path.is_absolute():
            path = core.ROOT / path
        path = path.resolve()
        asset_root = Path(os.environ.get("AGRIFM_ASSET_ROOT", core.ROOT)).expanduser().resolve()
        if not path.is_relative_to(asset_root):
            detail = "Evaluation blocked: the manifest must be inside AGRIFM_ASSET_ROOT."
        elif not path.is_file():
            detail = f"Evaluation blocked: manifest not found at {path.name}."
        else:
            try:
                configured_manifest = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as error:
                configured_manifest = None
                detail = f"Evaluation blocked: manifest could not be read: {error}"
            if configured_manifest is not None and not isinstance(configured_manifest, dict):
                detail = "Evaluation blocked: manifest root must be a JSON object."
                configured_manifest = None
            if configured_manifest is not None:
                required = {"dataset_path", "labels_path", "split_path", "models", "metric_config", "code_revision", "hardware_runtime"}
                missing = sorted(required - set(configured_manifest))
                if missing:
                    detail = f"Evaluation blocked: manifest fields missing: {', '.join(missing)}."
                else:
                    asset_paths = [configured_manifest["dataset_path"], configured_manifest["labels_path"], configured_manifest["split_path"]]
                    if not isinstance(configured_manifest["models"], dict):
                        detail = "Evaluation blocked: models must map selected model IDs to checkpoint paths."
                        asset_paths = []
                    else:
                        asset_paths.extend(value for value in configured_manifest["models"].values() if isinstance(value, str))
                        detail = ""
                        if configured_manifest.get("task") == "agrifieldnet-13-class-spectral-pixel-baseline":
                            asset_paths = [
                                asset for asset in asset_paths
                                if asset not in {"none", "none-required", "not-applicable"}
                            ]
                    missing_assets = []
                    for asset in asset_paths:
                        candidate = Path(asset).expanduser()
                        if not candidate.is_absolute():
                            candidate = path.parent / candidate
                        candidate = candidate.resolve()
                        if not candidate.is_relative_to(asset_root):
                            missing_assets.append(f"{asset} (outside AGRIFM_ASSET_ROOT)")
                        elif not candidate.is_file():
                            missing_assets.append(str(asset))
                    if missing_assets:
                        detail = "Evaluation blocked: required files are missing or outside the configured asset root: " + ", ".join(missing_assets)
                    elif not detail:
                        task = configured_manifest.get("task")
                        if task == "agrifieldnet-13-class-spectral-pixel-baseline":
                            selected_models = configured_manifest["models"]
                            if set(selected_models) != {"agrifieldnet-spectral-rf"}:
                                detail = ("Evaluation blocked: the only real adapter registered for this manifest "
                                          "is agrifieldnet-spectral-rf.")
                            else:
                                from ml.pipeline.run_agrifieldnet_baseline import run_baseline
                                dataset_root = (path.parent / configured_manifest["dataset_path"]).resolve()
                                if not dataset_root.is_relative_to(asset_root):
                                    detail = "Evaluation blocked: dataset_path is outside AGRIFM_ASSET_ROOT."
                                else:
                                    try:
                                        seed = configured_manifest["metric_config"].get("seed", 42)
                                        output_dir = asset_root / "evaluations" / job_id
                                        report = run_baseline(
                                            dataset_root,
                                            output_dir,
                                            seed=int(seed),
                                            max_pixels_per_tile=int(configured_manifest["metric_config"].get(
                                                "max_pixels_per_tile", 1000)),
                                            n_estimators=int(configured_manifest["metric_config"].get(
                                                "n_estimators", 100)),
                                            max_tiles=(
                                                int(configured_manifest["metric_config"]["max_tiles"])
                                                if configured_manifest["metric_config"].get("max_tiles") is not None
                                                else None
                                            ),
                                        )
                                        configured_manifest["manifest_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
                                        configured_manifest["observed_status"] = "completed"
                                        configured_manifest["execution_report"] = str(output_dir / "agrifieldnet_spectral_rf_report.json")
                                        manifest = {**stored, "evaluation_manifest": configured_manifest}
                                        detail = ("Real AgriFieldNet spectral-baseline inference completed. "
                                                  "This is a separate 13-class benchmark, not the approved "
                                                  "five-region, six-class foundation-model study.")
                                        completion_status = "completed"
                                    except (OSError, ValueError, RuntimeError) as error:
                                        detail = f"Evaluation failed safely: {error}"
                                        completion_status = "failed"
                        else:
                            detail = ("Evaluation blocked: manifest and files passed inventory checks, but no supported "
                                      "segmentation adapter is registered for this task. No inference was run.")
                            configured_manifest["manifest_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
                            configured_manifest["observed_status"] = "inventory_validated"
                            manifest = {**stored, "evaluation_manifest": configured_manifest}

    completed_at = datetime.now(timezone.utc).isoformat()
    manifest_json = json.dumps(manifest)
    result_payload = json.loads(row["result_json"]) if row["result_json"] else []
    if completion_status == "completed":
        execution_report = (manifest.get("evaluation_manifest") or {}).get("execution_report")
        if execution_report:
            report_path = Path(execution_report)
            if report_path.is_file():
                report = json.loads(report_path.read_text(encoding="utf-8"))
                macro_f1 = report["macro_f1_variants"]["present_classes"]["macro_f1"]
                result_payload = [{
                    "model_id": "agrifieldnet-spectral-rf",
                    "model_name": "AgriFieldNet Spectral Random Forest",
                    "color": "#4d7c57",
                    "accuracy": report["metrics"]["overall_accuracy"],
                    "f1": macro_f1,
                    "iou": report["metrics"]["mIoU"],
                    "kappa": None,
                    "latency": None,
                    "is_demo": False,
                    "benchmark": report["benchmark"],
                    "evaluation_status": report["evaluation_status"],
                    "evaluation_label": report["evaluation_label"],
                    "run_id": report["run_id"],
                    "report_path": str(report_path),
                }]
    with closing(connect()) as conn:
        conn.execute(
            """UPDATE evaluation_jobs
               SET status = ?, completed_at = ?, manifest_json = ?, result_json = ?, detail = ?
               WHERE id = ?""",
            (completion_status, completed_at, manifest_json, json.dumps(result_payload), detail, job_id),
        )
        conn.commit()
    return {
        "id": job_id,
        "run_id": row["run_id"],
        "status": completion_status,
        "created_at": row["created_at"],
        "completed_at": completed_at,
        "manifest": json.loads(manifest_json) if manifest_json else None,
        "readiness": json.loads(manifest_json).get("readiness_report"),
        "results": result_payload,
        "detail": detail,
        "provenance_status": "declared_unverified" if row["provenance_json"] else "not_recorded",
    }
