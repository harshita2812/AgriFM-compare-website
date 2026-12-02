import json
import csv
import hashlib
import os
import re
import random
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from apps.api import main as core
from apps.api.db import connect
from apps.api.db import ROOT
from ml.geospatial import point_in_geojson, validate_geojson, validate_spatial_assignments
from ml.adapters import list_adapters, list_pinned_model_readiness


router = APIRouter()


class DatasetImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{1,63}$")
    name: str = Field(min_length=2, max_length=160)
    provider: str = Field(min_length=2, max_length=160)
    metadata: dict[str, Any]


class AOICreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=2, max_length=160)
    geometry: dict[str, Any]
    metadata: dict[str, Any] = Field(default_factory=dict)


class SplitCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=2, max_length=160)
    dataset_id: str
    aoi_id: str
    samples: list[dict[str, Any]] = Field(min_length=3, max_length=250000)
    seed: int = 42
    train_fraction: float = Field(default=0.7, gt=0, lt=1)
    validation_fraction: float = Field(default=0.15, gt=0, lt=1)


def _dataset_record(row: Any) -> dict[str, Any]:
    item = dict(row)
    try:
        item["metadata"] = json.loads(item.pop("metadata_json", "{}") or "{}")
    except (TypeError, json.JSONDecodeError):
        item["metadata"] = {}
    item["is_demo"] = bool(item.get("is_demo", False))
    return item


@router.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/api/models")
def get_models() -> list[dict[str, Any]]:
    with closing(connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM models ORDER BY CASE id WHEN 'prithvi' THEN 0 WHEN 'satmae' THEN 1 WHEN 'croma' THEN 2 ELSE 3 END"
        ).fetchall()
    return [
        {
            key: row[key]
            for key in ("id", "name", "provider", "family", "parameters", "modality", "description", "color")
        } | {"is_demo": True}
        for row in rows
    ]


@router.get("/api/models/adapters")
def get_model_adapters() -> dict[str, Any]:
    items = list_adapters()
    pinned = list_pinned_model_readiness()
    return {"items": items, "count": len(items), "supported": bool(items),
        "pinned": pinned,
        "message": None if items else "No task-specific crop-segmentation adapter is registered; evaluation remains blocked."}


@router.get("/api/regions")
def get_regions() -> list[dict[str, Any]]:
    with closing(connect()) as conn:
        return [
            {**dict(row), "is_demo": True}
            for row in conn.execute("SELECT * FROM regions ORDER BY name")
        ]


@router.get("/api/datasets")
def get_datasets(
    q: str | None = Query(default=None, max_length=160),
    sensor: str | None = Query(default=None, max_length=80),
    data_format: str | None = Query(default=None, max_length=40),
) -> list[dict[str, Any]]:
    with closing(connect()) as conn:
        rows = [_dataset_record(row) for row in conn.execute("SELECT * FROM datasets ORDER BY name")]
    needle = (q or "").casefold()
    return [row for row in rows if
        (not needle or needle in json.dumps(row, ensure_ascii=False).casefold()) and
        (not sensor or str(row["metadata"].get("sensor", "")).casefold() == sensor.casefold()) and
        (not data_format or str(row["metadata"].get("data_format", "")).casefold() == data_format.casefold())]


@router.get("/api/datasets/{dataset_id}")
def get_dataset(dataset_id: str) -> dict[str, Any]:
    with closing(connect()) as conn:
        row = conn.execute("SELECT * FROM datasets WHERE id = ?", (dataset_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    return _dataset_record(row)


@router.post("/api/datasets", status_code=201)
def import_dataset(request: DatasetImportRequest) -> dict[str, Any]:
    metadata = request.metadata
    for field in ("version", "license", "data_format", "sensor", "label_schema"):
        if not isinstance(metadata.get(field), str) or not metadata[field].strip():
            raise HTTPException(status_code=422, detail=f"Dataset metadata requires a non-empty '{field}' value.")
    local_path = metadata.get("local_path")
    if local_path is not None:
        root = Path(os.environ.get("AGRIFM_ASSET_ROOT", ROOT)).expanduser().resolve()
        candidate = (root / local_path).resolve() if not Path(local_path).is_absolute() else Path(local_path).resolve()
        if not candidate.is_relative_to(root):
            raise HTTPException(status_code=422, detail="Dataset files must be inside AGRIFM_ASSET_ROOT.")
        metadata["local_path"] = str(candidate)
    safe_name = request.name.strip()
    dataset_type = str(metadata.get("data_format", "Unspecified"))
    resolution = str(metadata.get("spatial_resolution", "Unspecified"))
    coverage = str(metadata.get("geographic_coverage", "Unspecified"))
    with closing(connect()) as conn:
        exists = conn.execute("SELECT id FROM datasets WHERE id = ?", (request.id,)).fetchone()
        if exists:
            raise HTTPException(status_code=409, detail="Dataset identifier already exists.")
        conn.execute(
            """INSERT INTO datasets
               (id, name, provider, resolution, coverage, type, status, is_demo, metadata_json)
               VALUES (?, ?, ?, ?, ?, ?, 'Metadata only', FALSE, ?)""",
            (request.id, safe_name, request.provider.strip(), resolution, coverage, dataset_type,
             json.dumps(metadata, ensure_ascii=False)),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM datasets WHERE id = ?", (request.id,)).fetchone()
    return _dataset_record(row)


@router.post("/api/datasets/import/agrifieldnet", status_code=201)
def register_imported_agrifieldnet() -> dict[str, Any]:
    """Register only a complete, locally present AgriFieldNet import manifest."""
    root = Path(os.environ.get("AGRIFM_ASSET_ROOT", ROOT)).expanduser().resolve()
    manifest_path = root / "data" / "raw" / "agrifieldnet-competition" / "v1.0" / "import-manifest.json"
    if not manifest_path.is_file():
        raise HTTPException(status_code=409, detail="AgriFieldNet v1.0 is not imported. Run the documented acquisition command first.")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise HTTPException(status_code=422, detail=f"AgriFieldNet import manifest is unreadable: {error}") from error
    source = manifest.get("source") or {}
    inventory = manifest.get("inventory") or {}
    objects = manifest.get("objects")
    if source.get("license") != "CC-BY-4.0" or source.get("doi") != "https://doi.org/10.34911/rdnt.wu92p1":
        raise HTTPException(status_code=422, detail="Manifest does not verify the expected AgriFieldNet release and CC BY 4.0 terms.")
    if not isinstance(objects, list) or len(objects) != inventory.get("object_count"):
        raise HTTPException(status_code=422, detail="Manifest object count does not match its imported inventory.")
    try:
        manifest_sha256 = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    except OSError as error:
        raise HTTPException(status_code=422, detail=f"Could not hash AgriFieldNet manifest: {error}") from error
    with closing(connect()) as conn:
        registered = conn.execute("SELECT * FROM datasets WHERE id = ?", ("agrifieldnet-v1",)).fetchone()
    if registered:
        existing = _dataset_record(registered)
        if (existing["metadata"].get("sha256") == manifest_sha256
                and existing["metadata"].get("collection_object_count") == len(objects)):
            if existing["is_demo"]:
                with closing(connect()) as conn:
                    conn.execute("UPDATE datasets SET is_demo = FALSE WHERE id = ?", ("agrifieldnet-v1",))
                    conn.commit()
                    row = conn.execute("SELECT * FROM datasets WHERE id = ?", ("agrifieldnet-v1",)).fetchone()
                return _dataset_record(row)
            return existing
    missing: list[str] = []
    for item in objects:
        relative = Path(item.get("relative_path", ""))
        candidate = (manifest_path.parent / relative).resolve()
        if not candidate.is_relative_to(manifest_path.parent.resolve()) or not candidate.is_file():
            missing.append(item.get("relative_path", "(invalid path)"))
        elif candidate.stat().st_size != item.get("size_bytes"):
            missing.append(item.get("relative_path", "(size mismatch)"))
    if missing:
        raise HTTPException(status_code=409, detail=f"Imported collection is incomplete or has size mismatches ({len(missing)} objects; first: {', '.join(missing[:5])}).")

    metadata = {
        "version": "1.0", "license": "CC-BY-4.0", "license_url": source["license_url"],
        "data_format": "GeoTIFF collection + JSON manifest", "sensor": source["sensor"],
        "label_schema": "AgriFieldNet v1.0 train raster class masks; field IDs stored separately",
        "local_path": str(manifest_path), "sha256": manifest_sha256,
        "spatial_resolution": "10 m", "geographic_coverage": ", ".join(source["geographic_coverage"]),
        "coverage_states": source["geographic_coverage"], "supported_crops": [
            "Wheat", "Mustard", "Lentil", "Green pea", "Sugarcane", "Garlic", "Maize",
            "Gram", "Coriander", "Potato", "Berseem", "Rice", "Fallow",
        ],
        "supported_tasks": ["crop classification", "crop mapping"],
        "supported_models": [],
        "temporal_coverage": "2021 single-season benchmark imagery; no multi-season sequence",
        "ground_truth_source": source["ground_truth"], "doi": source["doi"],
        "collection_manifest": str(manifest_path), "collection_object_count": len(objects),
        "import_integrity": manifest.get("import_integrity"),
        "evaluation_limitations": source.get("limitations", []),
    }
    request = DatasetImportRequest(id="agrifieldnet-v1", name="AgriFieldNet Competition v1.0",
        provider="Radiant Earth Foundation / IDinsight", metadata=metadata)
    return import_dataset(request)


@router.post("/api/datasets/{dataset_id}/validate")
def validate_dataset(dataset_id: str) -> dict[str, Any]:
    with closing(connect()) as conn:
        row = conn.execute("SELECT * FROM datasets WHERE id = ?", (dataset_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    dataset = _dataset_record(row)
    info = dataset["metadata"]
    local_path = info.get("local_path")
    report: dict[str, Any] = {"dataset_id": dataset_id, "metadata_complete": True, "file_verified": False,
        "compatible": False, "blockers": [], "warnings": [], "inspection": {}}
    required = ("version", "license", "data_format", "sensor", "label_schema")
    missing = [field for field in required if not info.get(field)]
    report["metadata_complete"] = not missing
    report["blockers"].extend(f"Missing required dataset metadata: {field}." for field in missing)
    if not local_path:
        report["blockers"].append("No local_path is registered; add the authorized dataset under AGRIFM_ASSET_ROOT.")
    else:
        root = Path(os.environ.get("AGRIFM_ASSET_ROOT", ROOT)).expanduser().resolve()
        path = Path(local_path).resolve()
        if not path.is_relative_to(root):
            report["blockers"].append("Dataset path is outside AGRIFM_ASSET_ROOT.")
        elif not path.is_file():
            report["blockers"].append(f"Dataset file is missing: {path.name}.")
        else:
            checksum = hashlib.sha256()
            with path.open("rb") as stream:
                while chunk := stream.read(1024 * 1024):
                    checksum.update(chunk)
            digest = checksum.hexdigest()
            expected = info.get("sha256")
            report["sha256"] = digest
            report["file_verified"] = bool(expected and digest.casefold() == str(expected).casefold())
            if not expected:
                report["blockers"].append("No expected SHA-256 was supplied; file integrity cannot be verified.")
            elif not report["file_verified"]:
                report["blockers"].append("SHA-256 mismatch; verify the source file before evaluation.")
            suffix = path.suffix.casefold()
            try:
                if suffix in (".geojson", ".json"):
                    payload = json.loads(path.read_text(encoding="utf-8"))
                    features = payload.get("features") if payload.get("type") == "FeatureCollection" else None
                    if features is not None:
                        report["inspection"] = {"format": "GeoJSON", "feature_count": len(features),
                            "property_fields": sorted({key for feature in features for key in (feature.get("properties") or {})})}
                    else:
                        report["inspection"] = {"format": "JSON", "top_level_type": payload.get("type") if isinstance(payload, dict) else type(payload).__name__}
                elif suffix == ".csv":
                    with path.open(encoding="utf-8-sig", newline="") as stream:
                        reader = csv.DictReader(stream)
                        report["inspection"] = {"format": "CSV", "columns": reader.fieldnames or [], "row_count": sum(1 for _ in reader)}
                elif suffix in (".tif", ".tiff"):
                    try:
                        import rasterio
                        with rasterio.open(path) as raster:
                            report["inspection"] = {"format": "GeoTIFF", "width": raster.width, "height": raster.height,
                                "bands": raster.count, "crs": str(raster.crs), "bounds": list(raster.bounds), "dtype": list(raster.dtypes)}
                    except ImportError:
                        report["warnings"].append("Install the optional rasterio dependency to inspect GeoTIFF structure.")
                elif suffix == ".zip":
                    with zipfile.ZipFile(path) as archive:
                        report["inspection"] = {"format": "ZIP", "file_count": len(archive.infolist()),
                            "members": [entry.filename for entry in archive.infolist()[:100]]}
                else:
                    report["warnings"].append(f"No structural inspector is configured for {suffix or 'this file type'}.")
            except (OSError, ValueError, json.JSONDecodeError, zipfile.BadZipFile, csv.Error) as error:
                report["blockers"].append(f"Dataset structure could not be read: {error}.")
    report["compatible"] = not report["blockers"] and bool(info.get("supported_tasks"))
    if not info.get("supported_tasks"):
        report["warnings"].append("No supported task is declared; compatibility with the crop mapping task is unverified.")
    report["status"] = "validated" if report["compatible"] else "blocked"
    info["last_validation"] = {"checked_at": datetime.now(timezone.utc).isoformat(), **report}
    with closing(connect()) as conn:
        conn.execute("UPDATE datasets SET metadata_json = ?, status = ? WHERE id = ? AND is_demo = FALSE",
            (json.dumps(info, ensure_ascii=False), "File checksum verified" if report["file_verified"] else "Metadata only", dataset_id))
        conn.commit()
    return report


@router.get("/api/datasets/{dataset_id}/compatibility")
def dataset_compatibility(
    dataset_id: str,
    task: str = Query(default="crop mapping", max_length=120),
    crop: str | None = Query(default=None, max_length=80),
    region_id: str | None = Query(default=None, max_length=80),
    model_id: str | None = Query(default=None, max_length=80),
    sensor: str | None = Query(default=None, max_length=80),
    bands: str | None = Query(default=None, max_length=300),
    aoi_id: str | None = Query(default=None, max_length=80),
    spatial_resolution: str | None = Query(default=None, max_length=80),
    image_size: str | None = Query(default=None, max_length=80),
    label_format: str | None = Query(default=None, max_length=80),
    temporal: str | None = Query(default=None, max_length=120),
) -> dict[str, Any]:
    with closing(connect()) as conn:
        row = conn.execute("SELECT * FROM datasets WHERE id = ?", (dataset_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    metadata = _dataset_record(row)["metadata"]
    checks = {
        "task": (task, metadata.get("supported_tasks")),
        "crop": (crop, metadata.get("supported_crops")),
        "region": (region_id, metadata.get("supported_regions")),
        "model": (model_id, metadata.get("supported_models")),
        "sensor": (sensor, [metadata.get("sensor")] if metadata.get("sensor") else None),
        "bands": ([part.strip() for part in bands.split(",")] if bands else None, metadata.get("bands")),
        "spatial_resolution": (spatial_resolution, metadata.get("spatial_resolution")),
        "image_size": (image_size, metadata.get("image_size")),
        "label_format": (label_format, metadata.get("label_format")),
        "temporal": (temporal, metadata.get("temporal_coverage")),
    }
    results = {}
    blockers = []
    for name, (requested, declared) in checks.items():
        if requested is None:
            continue
        if not declared:
            results[name] = "unverified"
            blockers.append(f"Dataset does not declare supported {name} coverage.")
        elif isinstance(requested, list):
            if isinstance(declared, str):
                declared = [declared]
            normalized = {str(value).casefold() for value in declared}
            missing = [value for value in requested if str(value).casefold() not in normalized]
            results[name] = "compatible" if not missing else "incompatible"
            if missing:
                blockers.append(f"Dataset is missing required {name}: {', '.join(missing)}.")
        else:
            if isinstance(declared, str):
                declared = [declared]
            results[name] = "compatible" if str(requested).casefold() in {str(value).casefold() for value in declared} else "incompatible"
            if results[name] == "incompatible":
                blockers.append(f"Dataset does not support requested {name} '{requested}'.")
    if aoi_id:
        with closing(connect()) as conn:
            aoi = conn.execute("SELECT metadata_json, name FROM aois WHERE id = ?", (aoi_id,)).fetchone()
        if not aoi:
            raise HTTPException(status_code=404, detail="AOI not found.")
        aoi_metadata = json.loads(aoi["metadata_json"])
        coverage_bounds = metadata.get("coverage_bounds")
        if not isinstance(coverage_bounds, list) or len(coverage_bounds) != 4:
            results["aoi_coverage"] = "unverified"
            blockers.append("Dataset does not declare coverage bounds; AOI intersection cannot be verified.")
        else:
            bounds = aoi_metadata.get("bounds")
            contained = (isinstance(bounds, list) and len(bounds) == 4
                and coverage_bounds[0] <= bounds[0] and coverage_bounds[1] <= bounds[1]
                and coverage_bounds[2] >= bounds[2] and coverage_bounds[3] >= bounds[3])
            results["aoi_coverage"] = "compatible" if contained else "incompatible"
            if not contained:
                blockers.append(f"Dataset coverage does not fully contain AOI '{aoi['name']}'.")
    return {"dataset_id": dataset_id, "requested": {"task": task, "crop": crop, "region_id": region_id,
        "model_id": model_id, "sensor": sensor, "bands": bands.split(",") if bands else None,
        "aoi_id": aoi_id, "spatial_resolution": spatial_resolution, "image_size": image_size,
        "label_format": label_format, "temporal": temporal},
        "checks": results, "compatible": not blockers, "status": "compatible" if not blockers else "blocked",
        "blockers": blockers,
        "warning": "Compatibility uses declared metadata and does not replace file, license, spatial coverage, or ground-truth verification."}


@router.get("/api/aois")
def get_aois() -> list[dict[str, Any]]:
    with closing(connect()) as conn:
        rows = conn.execute("SELECT * FROM aois ORDER BY created_at DESC").fetchall()
    return [{"id": row["id"], "name": row["name"], "geometry": json.loads(row["geometry_json"]),
        "metadata": json.loads(row["metadata_json"]), "area_km2": row["area_km2"], "created_at": row["created_at"]} for row in rows]


@router.post("/api/aois", status_code=201)
def create_aoi(request: AOICreateRequest) -> dict[str, Any]:
    try:
        report = validate_geojson(request.geometry)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    aoi_id = str(uuid4())
    created_at = datetime.now(timezone.utc).isoformat()
    with closing(connect()) as conn:
        conn.execute("INSERT INTO aois (id, name, geometry_json, metadata_json, area_km2, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (aoi_id, request.name, json.dumps(report["geometry"]), json.dumps({**request.metadata, **{k: report[k] for k in ("bounds", "crs", "area_method")}}), report["area_km2"], created_at))
        conn.commit()
    return {"id": aoi_id, "name": request.name, **report, "metadata": request.metadata, "created_at": created_at}


@router.post("/api/splits/validate")
def validate_split(samples: list[dict[str, Any]]) -> dict[str, Any]:
    try:
        return validate_spatial_assignments(samples)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/api/splits", status_code=201)
def create_split(request: SplitCreateRequest) -> dict[str, Any]:
    if request.train_fraction + request.validation_fraction >= 1:
        raise HTTPException(status_code=422, detail="Train and validation fractions must sum to less than 1.")
    shuffled = [dict(sample) for sample in request.samples]
    if any(not isinstance(sample.get("sample_id"), str) or not sample.get("sample_id", "").strip() for sample in shuffled):
        raise HTTPException(status_code=422, detail="Each sample requires a non-empty sample_id.")
    if any(not isinstance(sample.get("spatial_block_id"), str) or not sample.get("spatial_block_id", "").strip() for sample in shuffled):
        raise HTTPException(status_code=422, detail="Each sample requires a spatial_block_id for leakage-safe assignment.")
    with closing(connect()) as conn:
        aoi_row = conn.execute("SELECT geometry_json FROM aois WHERE id = ?", (request.aoi_id,)).fetchone()
    if not aoi_row:
        raise HTTPException(status_code=404, detail="AOI not found.")
    aoi_geometry = json.loads(aoi_row["geometry_json"])
    for sample in shuffled:
        lon, lat = sample.get("longitude"), sample.get("latitude")
        if not isinstance(lon, (int, float)) or not isinstance(lat, (int, float)):
            raise HTTPException(status_code=422, detail=f"Sample {sample['sample_id']} requires numeric longitude and latitude for AOI coverage validation.")
        if not point_in_geojson(float(lon), float(lat), aoi_geometry):
            raise HTTPException(status_code=422, detail=f"Sample {sample['sample_id']} falls outside the selected AOI.")
    blocks: dict[str, list[dict[str, Any]]] = {}
    for sample in shuffled:
        blocks.setdefault(sample["spatial_block_id"], []).append(sample)
    if len(blocks) < 3:
        raise HTTPException(status_code=422, detail="At least three distinct spatial blocks are needed to populate train, validation, and test sets.")
    order = list(blocks)
    random.Random(request.seed).shuffle(order)
    targets = {"train": request.train_fraction, "validation": request.validation_fraction,
        "test": 1 - request.train_fraction - request.validation_fraction}
    assigned: dict[str, list[dict[str, Any]]] = {key: [] for key in targets}
    total = len(shuffled)
    split_names = list(targets)
    for index, block_id in enumerate(order):
        if index < len(split_names):
            split = split_names[index]
        else:
            split = max(targets, key=lambda key: (targets[key] * total - len(assigned[key]), -split_names.index(key)))
        assigned[split].extend(blocks[block_id])
    records = [{**sample, "split": split} for split, rows in assigned.items() for sample in rows]
    try:
        report = validate_spatial_assignments(records)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    if not report["valid"] or any(not report["counts"][key] for key in targets):
        raise HTTPException(status_code=422, detail={"message": "Generated split is invalid or empty.", "validation": report})
    with closing(connect()) as conn:
        if not conn.execute("SELECT id FROM datasets WHERE id = ?", (request.dataset_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Dataset not found.")
        if not conn.execute("SELECT id FROM aois WHERE id = ?", (request.aoi_id,)).fetchone():
            raise HTTPException(status_code=404, detail="AOI not found.")
        split_id = str(uuid4())
        created_at = datetime.now(timezone.utc).isoformat()
        assignments_json = json.dumps(records, sort_keys=True, separators=(",", ":"))
        assignment_sha256 = hashlib.sha256(assignments_json.encode("utf-8")).hexdigest()
        report["sha256"] = assignment_sha256
        conn.execute("""INSERT INTO spatial_splits (id, name, dataset_id, aoi_id, method, seed, assignments_json, validation_json, created_at)
            VALUES (?, ?, ?, ?, 'spatial_block_holdout', ?, ?, ?, ?)""",
            (split_id, request.name, request.dataset_id, request.aoi_id, str(request.seed), assignments_json, json.dumps(report), created_at))
        conn.commit()
    return {"id": split_id, "name": request.name, "dataset_id": request.dataset_id, "aoi_id": request.aoi_id,
        "method": "spatial_block_holdout", "seed": request.seed, "assignments": records, "validation": report, "created_at": created_at}


@router.get("/api/splits")
def get_splits() -> list[dict[str, Any]]:
    with closing(connect()) as conn:
        rows = conn.execute("SELECT * FROM spatial_splits ORDER BY created_at DESC").fetchall()
    return [{"id": row["id"], "name": row["name"], "dataset_id": row["dataset_id"], "aoi_id": row["aoi_id"],
        "method": row["method"], "seed": row["seed"], "assignments": json.loads(row["assignments_json"]),
        "validation": json.loads(row["validation_json"]), "created_at": row["created_at"]} for row in rows]


@router.get("/api/crops")
def get_crops() -> dict[str, Any]:
    return {"items": core.CROPS, "is_demo": True}


@router.get("/api/runs")
def get_runs() -> list[dict[str, Any]]:
    with closing(connect()) as conn:
        rows = conn.execute("SELECT * FROM runs ORDER BY created_at DESC").fetchall()
    return [
        ({
            **dict(row),
            "model_ids": json.loads(row["model_ids"]),
            "results": core.run_results(json.loads(row["model_ids"]), row["crop"], json.loads(row["results_json"])),
            "is_demo": not core.study_evaluated(),
        } | core.run_disclosure_fields(json.loads(row["provenance_json"]) if row["provenance_json"] else None, row["crop"]))
        for row in rows
    ]


@router.post("/api/runs")
def create_run(request: core.RunRequest) -> dict[str, Any]:
    if len(set(request.model_ids)) != len(request.model_ids):
        raise HTTPException(status_code=422, detail="Choose each model only once.")
    if request.crop not in core.CROPS:
        raise HTTPException(status_code=422, detail="Select a supported crop.")
    provenance = request.provenance.model_dump(mode="json", exclude_none=True) if request.provenance else None
    unknown_revision_models = set((provenance or {}).get("model_revisions", {})) - set(request.model_ids)
    if unknown_revision_models:
        raise HTTPException(
            status_code=422,
            detail=f"Model revisions must refer only to selected models: {', '.join(sorted(unknown_revision_models))}.",
        )
    with closing(connect()) as conn:
        region = conn.execute("SELECT id, name FROM regions WHERE id = ?", (request.region_id,)).fetchone()
        dataset = conn.execute("SELECT id, name FROM datasets WHERE id = ?", (request.dataset_id,)).fetchone()
        model_rows = conn.execute(
            f"SELECT id FROM models WHERE id IN ({','.join('?' for _ in request.model_ids)})",
            request.model_ids,
        ).fetchall()
    if not region:
        raise HTTPException(status_code=404, detail="Region not found.")
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    if len(model_rows) != len(request.model_ids):
        raise HTTPException(status_code=404, detail="One or more selected models were not found.")

    results = core.unevaluated_results(request.model_ids)
    run = {
        "id": str(uuid4()),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "region_id": request.region_id,
        "region_name": region["name"],
        "crop": request.crop,
        "season": request.season,
        "dataset_id": request.dataset_id,
        "dataset_name": dataset["name"],
        "model_ids": request.model_ids,
        "results": core.run_results(request.model_ids, request.crop, results),
        "is_demo": not core.study_evaluated(),
        **core.run_disclosure_fields(provenance, request.crop),
    }
    with closing(connect()) as conn:
        conn.execute(
            """INSERT INTO runs
               (id, created_at, region_id, crop, season, dataset_id, model_ids, results_json, is_demo, provenance_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, TRUE, ?)""",
            (run["id"], run["created_at"], run["region_id"], run["crop"], run["season"], run["dataset_id"],
             json.dumps(run["model_ids"]), json.dumps(results), json.dumps(provenance) if provenance else None),
        )
        conn.commit()
    return run


@router.get("/api/dashboard")
def get_dashboard() -> dict[str, Any]:
    models = get_models()
    runs = get_runs()
    regions = get_regions()
    # Pass explicit defaults because FastAPI's Query marker objects are used
    # when this route helper is called directly from another backend handler.
    datasets = get_datasets(q=None, sensor=None, data_format=None)
    latest = runs[0] if runs else None
    real_evaluation_count = sum(1 for run in runs if run.get("is_demo") is False)
    demo_run_count = sum(1 for run in runs if run.get("is_demo") is True)
    return {
        "is_demo": True,
        "model_count": len(models),
        "experimental_models": {
            "synthetic_crop_type": {
                "status": "synthetic data, not validated",
                "selectable": False,
                "reason": "Excluded from model comparisons because the available synthetic dataset has unverified provenance, the historical artifact used target-proxy columns, and a fair baseline comparison on validated data is unavailable.",
            }
        },
        "run_count": len(runs),
        "real_evaluation_count": real_evaluation_count,
        "demo_run_count": demo_run_count,
        "region_count": len(regions),
        "dataset_count": len(datasets),
        "top_model": None,
        "top_f1": None,
        "latest_run": latest,
        "models": models,
        "regions": regions,
        "runs": runs[:5],
    }


OWNER_DECISIONS = [
    {"id": "aoi-punjab", "title": "AOI boundary source for Punjab", "recommended_default": "Authoritative government/published administrative boundary with recorded source and version.", "unblocks": "Punjab imagery, label intersection, spatial blocks, leave-one-region-out fold."},
    {"id": "aoi-western-up", "title": "AOI boundary source for Western Uttar Pradesh", "recommended_default": "Supervisor-approved district set or polygon (not inferred from Delhi/NCR or a centre point).", "unblocks": "Western-UP imagery, labels, AOI, and regional test fold."},
    {"id": "aoi-maharashtra", "title": "AOI boundary source for Maharashtra", "recommended_default": "Approved districts or a published polygon with explicit provenance.", "unblocks": "Study coverage and imagery alignment."},
    {"id": "aoi-karnataka", "title": "AOI boundary source for Karnataka", "recommended_default": "Approved districts or a published polygon with explicit provenance.", "unblocks": "Study coverage and imagery alignment."},
    {"id": "aoi-bihar", "title": "AOI boundary source for Bihar", "recommended_default": "Approved districts or a published polygon with explicit provenance.", "unblocks": "Study coverage and imagery alignment."},
    {"id": "cotton", "title": "Cotton handling", "recommended_default": "Obtain licensed, independent Cotton ground truth before adding Cotton.", "unblocks": "Six-class target and any model head."},
    {"id": "class-schema", "title": "Target class schema", "recommended_default": "Retain Wheat/Rice/Cotton/Sugarcane/Maize/other until compatible data is identified.", "unblocks": "Label mapping, metrics, and model output mapping."},
    {"id": "label-source", "title": "Label source", "recommended_default": "Independently collected, licensed, spatially assigned ground truth (not model-derived land-cover maps).", "unblocks": "Real six-class ground truth and five-region evaluation."},
]
SIX_CLASS_FUTURE_COMMAND = (
    "python -m ml.pipeline.research_evaluation D:\\AgriFM-assets\\study\\six_class_manifest.json "
    "--output D:\\AgriFM-assets\\evaluations\\six-class\\preflight.json"
    "   # fails closed (exit 2) until all eight decisions are recorded in the manifest; "
    "the six-class training/evaluation runner itself is future work"
)


@router.get("/api/methodology")
def get_methodology() -> dict[str, Any]:
    return {
        "is_demo": True,
        "metrics": [
            {"name": "Per-class IoU and mIoU", "unit": "%", "description": "Overlap per class and mean IoU. Calculated for the AgriFieldNet 13-class benchmark; not yet calculated for the approved six-class task."},
            {"name": "Per-class F1 and macro F1", "unit": "%", "description": "Per-class F1, present-class macro F1, all-13-class macro F1, and weighted F1. Calculated for the AgriFieldNet 13-class benchmark; not yet calculated for the six-class task."},
            {"name": "Overall accuracy", "unit": "%", "description": "Fraction of correctly classified sampled pixels. Calculated for the AgriFieldNet 13-class benchmark only."},
            {"name": "Bootstrap confidence intervals", "unit": "95% CI", "description": "AgriFieldNet benchmark: 1,000-resample field-ID cluster bootstrap on out-of-fold predictions. Six-class study: spatial-block bootstrap planned, not calculated."},
            {"name": "Compute cost", "unit": "parameters, FLOPs, seconds/hectare", "description": "Planned measured resource cost under the documented CPU runtime; no measurements are currently available."},
            {"name": "Cohen's kappa", "unit": "0–1", "description": "Chance-corrected agreement between predictions and reference labels."},
            {"name": "Inference time", "unit": "ms / tile", "description": "Measured CPU encoder time per 256×256 tile for the AgriFieldNet probe (batch 1, documented hardware); not a deployment benchmark."},
        ],
        "protocol": [
            "Choose a region, crop, season, dataset, and at least two candidate models.",
            "The same region and crop context is applied to every selected model for a within-run comparison.",
            "The approved task is six-class semantic segmentation: Wheat, Rice, Cotton, Sugarcane, Maize, and other.",
            "The proposed split is leave-one-region-out with spatial-block cross-validation; block assignments and AOIs are not yet available.",
            "The CPU-friendly default is a frozen encoder with a lightweight segmentation head, using shared seed 42.",
            "The web interface does not execute inference. The AgriFieldNet 13-class benchmark (spectral RF, frozen ResNet-50 and Prithvi linear probes) was run offline by the pipeline; six-class metrics remain unevaluated until Phase-II.",
            "For a publishable result, calculate metrics on a documented, held-out, ground-truth-labelled dataset.",
        ],
        "owner_decisions": OWNER_DECISIONS,
        "future_command": SIX_CLASS_FUTURE_COMMAND,
        "future_work_status": "BLOCKED_ON_OWNER_DECISIONS",
    }
