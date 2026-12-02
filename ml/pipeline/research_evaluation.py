from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
APPROVED_CLASSES = ["Wheat", "Rice", "Cotton", "Sugarcane", "Maize", "other"]
APPROVED_REGIONS = ["punjab", "up", "maharashtra", "karnataka", "bihar"]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def preflight_research_evaluation(manifest_path: Path) -> dict[str, Any]:
    manifest_path = manifest_path.expanduser().resolve()
    blockers: list[str] = []

    if not manifest_path.is_file():
        return {
            "status": "BLOCKED",
            "can_execute": False,
            "manifest": str(manifest_path),
            "blockers": ["Evaluation manifest is missing."],
        }

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        return {
            "status": "BLOCKED",
            "can_execute": False,
            "manifest": str(manifest_path),
            "blockers": [f"Evaluation manifest cannot be parsed: {error}"],
        }

    if manifest.get("task") != "five-region-six-class-crop-segmentation":
        blockers.append("Manifest task must be five-region-six-class-crop-segmentation.")
    if manifest.get("classes") != APPROVED_CLASSES:
        blockers.append("Manifest class schema differs from the approved six-class schema.")
    if manifest.get("regions") != APPROVED_REGIONS:
        blockers.append("Manifest region order/list differs from the approved five-region study.")

    for field in ("imagery_manifest", "labels_manifest", "split_manifest", "models", "metric_config"):
        if field not in manifest:
            blockers.append(f"Required manifest field is missing: {field}.")

    aois = manifest.get("aois")
    if not isinstance(aois, dict):
        blockers.append("Approved AOI definitions are missing.")
    else:
        for region_id in APPROVED_REGIONS:
            aoi = aois.get(region_id)
            if not isinstance(aoi, dict):
                blockers.append(f"Approved AOI is missing for {region_id}.")
                continue
            if not aoi.get("approved"):
                blockers.append(f"AOI for {region_id} is not marked approved.")
            if not aoi.get("geometry_sha256") or not aoi.get("source") or not aoi.get("version"):
                blockers.append(f"AOI provenance or geometry hash is incomplete for {region_id}.")

    relative_artifacts = (
        "imagery_manifest",
        "labels_manifest",
        "split_manifest",
    )
    asset_root = manifest_path.parent
    for field in relative_artifacts:
        value = manifest.get(field)
        if not isinstance(value, str) or not value:
            continue
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = asset_root / path
        path = path.resolve()
        if not path.is_file():
            blockers.append(f"Required {field} file is missing: {path}")

    models = manifest.get("models")
    if not isinstance(models, dict) or not models:
        blockers.append("No model/checkpoint mapping is declared.")
    else:
        for model_id, model in models.items():
            if not isinstance(model, dict):
                blockers.append(f"Model entry is invalid: {model_id}.")
                continue
            for field in ("checkpoint_path", "checkpoint_sha256", "adapter_version", "segmentation_head"):
                if not model.get(field):
                    blockers.append(f"Model {model_id} is missing {field}.")
            checkpoint = model.get("checkpoint_path")
            if isinstance(checkpoint, str) and checkpoint:
                checkpoint_path = Path(checkpoint).expanduser()
                if not checkpoint_path.is_absolute():
                    checkpoint_path = asset_root / checkpoint_path
                checkpoint_path = checkpoint_path.resolve()
                if not checkpoint_path.is_file():
                    blockers.append(f"Checkpoint is missing for {model_id}: {checkpoint_path}")
                elif model.get("checkpoint_sha256"):
                    observed = sha256(checkpoint_path)
                    if observed.lower() != str(model["checkpoint_sha256"]).lower():
                        blockers.append(f"Checkpoint SHA-256 mismatch for {model_id}.")

    metric_config = manifest.get("metric_config")
    if not isinstance(metric_config, dict):
        blockers.append("Metric configuration is missing.")
    elif metric_config.get("block_bootstrap") is not True:
        blockers.append("Spatial block bootstrap must be enabled.")

    return {
        "status": "READY" if not blockers else "BLOCKED",
        "can_execute": not blockers,
        "manifest": str(manifest_path),
        "manifest_sha256": sha256(manifest_path),
        "approved_classes": APPROVED_CLASSES,
        "approved_regions": APPROVED_REGIONS,
        "blockers": blockers,
        "message": (
            "The manifest is complete; no inference is automatically claimed by preflight."
            if not blockers
            else "The original six-class, five-region foundation-model evaluation remains blocked."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Fail closed before a five-region, six-class foundation-model evaluation."
    )
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    report = preflight_research_evaluation(args.manifest)
    serialized = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized, encoding="utf-8")
    print(serialized, end="")
    if not report["can_execute"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
