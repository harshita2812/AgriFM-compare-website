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
        if key and status[key]["status"] == "NOT_RUN":
            status[key] = {
                "label": status[key]["label"],
                "status": evaluation_status,
                "run_id": report.get("run_id"),
                "report_path": str(report_path),
                "test_pixel_count": report.get("test_pixel_count"),
                "test_field_count": report.get("test_field_count"),
                "fold_count": len(report.get("cross_validation", {}).get("folds", [])),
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
