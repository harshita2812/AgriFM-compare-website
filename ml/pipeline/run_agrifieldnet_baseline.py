from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
import subprocess
import uuid
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from sklearn.ensemble import RandomForestClassifier

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml.evaluation import multiclass_segmentation_metrics
from ml.pipeline.acquire_agrifieldnet import EXPECTED_CLASSES


BAND_PATTERN = re.compile(r"_([B][A-Z0-9]+)_10m\.tif{1,2}$", re.IGNORECASE)


def tile_id_from_label(path: Path) -> str:
    match = re.search(r"_([0-9a-f]{5})\.tif{1,2}$", path.name, re.IGNORECASE)
    if not match:
        raise ValueError(f"Cannot determine tile ID from label path: {path}")
    return match.group(1).lower()


def discover_training_tiles(root: Path, max_tiles: int | None = None) -> list[dict[str, Any]]:
    label_dir = root / "train_labels"
    source_dir = root / "source"
    if not label_dir.is_dir() or not source_dir.is_dir():
        raise ValueError("AgriFieldNet root must contain source/ and train_labels/")

    label_paths = sorted(
        path for path in label_dir.glob("*_labels_train_*.tif*")
        if "_field_ids" not in path.name
    )
    if max_tiles is not None:
        label_paths = label_paths[:max_tiles]
    tiles = []
    for label_path in label_paths:
        tile_id = tile_id_from_label(label_path)
        field_path = next(iter(sorted(label_dir.glob(f"*{tile_id}_field_ids.tif*"))), None)
        if field_path is None:
            raise ValueError(f"Missing field-ID raster for tile {tile_id}")

        band_paths: dict[str, Path] = {}
        for band in ("B01", "B02", "B03", "B04", "B05", "B06", "B07", "B08", "B09", "B11", "B12", "B8A"):
            candidates = list(source_dir.glob(f"**/*{tile_id}_{band}_10m.tif*"))
            if len(candidates) != 1:
                raise ValueError(f"Expected one {band} raster for tile {tile_id}, found {len(candidates)}")
            band_paths[band] = candidates[0]
        tiles.append({"tile_id": tile_id, "bands": band_paths, "labels": label_path, "field_ids": field_path})
    if not tiles:
        raise ValueError("No AgriFieldNet training tiles were discovered.")
    return tiles


def sample_pixels(
    root: Path,
    tiles: list[dict[str, Any]],
    max_pixels: int,
    seed: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, dict[str, Any]]:
    rng = np.random.default_rng(seed)
    features = []
    labels = []
    field_ids = []
    tile_counts: dict[str, int] = {}
    tile_ids = []
    missing_pixel_counts: dict[str, int] = {}

    for tile in tiles:
        band_arrays = []
        with rasterio.open(tile["labels"]) as label_raster:
            label = label_raster.read(1)
            label_profile = (label_raster.width, label_raster.height, label_raster.crs, label_raster.transform)
        with rasterio.open(tile["field_ids"]) as field_raster:
            field = field_raster.read(1)
            field_profile = (field_raster.width, field_raster.height, field_raster.crs, field_raster.transform)
        if label_profile != field_profile:
            raise ValueError(f"Label/field-ID grid mismatch for tile {tile['tile_id']}")
        for band in ("B02", "B03", "B04", "B05", "B06", "B07", "B08", "B8A", "B11", "B12"):
            with rasterio.open(tile["bands"][band]) as band_raster:
                band_arrays.append(band_raster.read(1).astype(np.float32))
                band_profile = (band_raster.width, band_raster.height, band_raster.crs, band_raster.transform)
                if band_profile != label_profile:
                    raise ValueError(f"{band}/label grid mismatch for tile {tile['tile_id']}")

        data = np.stack(band_arrays, axis=-1)
        valid = (
            (label != 0)
            & (field != 0)
            & np.isfinite(data).all(axis=-1)
            & np.all(data != 0, axis=-1)
        )
        missing_pixel_counts[tile["tile_id"]] = int(np.prod(label.shape) - np.count_nonzero(valid))
        y = label[valid]
        x = data[valid]
        f = field[valid].astype(np.int64)
        if len(y) == 0:
            continue
        take = min(len(y), max_pixels)
        selected = rng.choice(len(y), size=take, replace=False)
        features.append(x[selected])
        labels.append(y[selected])
        field_ids.append(f[selected])
        tile_ids.extend([tile["tile_id"]] * int(take))
        tile_counts[tile["tile_id"]] = int(take)

    if not features:
        raise ValueError("No valid labeled pixels were found.")
    return (
        np.concatenate(features),
        np.concatenate(labels),
        np.concatenate(field_ids),
        np.asarray(tile_ids),
        {
            "tile_pixel_counts": tile_counts,
            "missing_or_invalid_pixel_counts": missing_pixel_counts,
            "pixel_count": sum(tile_counts.values()),
        },
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git_revision() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unavailable"


def dependency_versions() -> dict[str, str]:
    result = {}
    for package in ("numpy", "rasterio", "scikit-learn", "joblib"):
        try:
            result[package] = version(package)
        except PackageNotFoundError:
            result[package] = "unavailable"
    return result


def run_baseline(
    dataset_root: Path,
    output_dir: Path,
    seed: int = 42,
    max_pixels_per_tile: int = 1000,
    n_estimators: int = 100,
    max_tiles: int | None = None,
) -> dict[str, Any]:
    started_at = datetime.now(timezone.utc)
    started_ns = time.perf_counter_ns()
    dataset_root = dataset_root.resolve()
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = dataset_root / "import-manifest.json"
    if not manifest_path.is_file():
        raise ValueError("AgriFieldNet import manifest is missing.")

    if max_tiles is not None and max_tiles < 3:
        raise ValueError("max_tiles must be at least 3 for a smoke benchmark.")
    tiles = discover_training_tiles(dataset_root, max_tiles=max_tiles)
    features, labels, field_ids, tile_ids, sample_report = sample_pixels(
        dataset_root, tiles, max_pixels=max_pixels_per_tile, seed=seed,
    )

    unique_fields = np.unique(field_ids)
    if len(unique_fields) < 3:
        raise ValueError("At least three field-ID groups are required for a held-out benchmark.")
    rng = np.random.default_rng(seed)
    rng.shuffle(unique_fields)
    test_fields = set(unique_fields[: max(1, len(unique_fields) // 5)].tolist())
    train_mask = np.array([int(field) not in test_fields for field in field_ids])
    test_mask = ~train_mask
    if not train_mask.any() or not test_mask.any():
        raise ValueError("Field-ID split produced an empty train or test partition.")

    model = RandomForestClassifier(
        n_estimators=n_estimators,
        max_depth=None,
        n_jobs=-1,
        random_state=seed,
        class_weight="balanced",
    )
    model.fit(features[train_mask], labels[train_mask])
    predictions = model.predict(features[test_mask])
    class_ids = sorted(int(value) for value in np.unique(labels).tolist())
    class_names = [EXPECTED_CLASSES.get(value, f"class-{value}") for value in class_ids]
    metrics = multiclass_segmentation_metrics(
        predictions=predictions,
        labels=labels[test_mask],
        class_ids=class_ids,
        class_names=class_names,
    )

    model_path = output_dir / "agrifieldnet_spectral_rf.joblib"
    import joblib
    run_id = str(uuid.uuid4())
    completed_at = datetime.now(timezone.utc)
    duration_ms = (time.perf_counter_ns() - started_ns) / 1_000_000
    train_field_ids = sorted(int(value) for value in np.unique(field_ids[train_mask]).tolist())
    test_field_ids = sorted(int(value) for value in test_fields)
    split_manifest = {
        "run_id": run_id,
        "method": "global_field_id_holdout",
        "seed": seed,
        "train_field_ids": train_field_ids,
        "test_field_ids": test_field_ids,
        "field_overlap": sorted(set(train_field_ids) & set(test_field_ids)),
        "train_field_count": len(train_field_ids),
        "test_field_count": len(test_field_ids),
    }
    split_path = output_dir / "agrifieldnet_field_holdout_split.json"
    split_path.write_text(json.dumps(split_manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    predictions_path = output_dir / "agrifieldnet_test_predictions.npz"
    np.savez(
        predictions_path,
        labels=labels[test_mask],
        predictions=predictions,
        field_ids=field_ids[test_mask],
        tile_ids=tile_ids[test_mask],
    )

    joblib.dump(
        {
            "model": model,
            "bands": ["B02", "B03", "B04", "B05", "B06", "B07", "B08", "B8A", "B11", "B12"],
            "class_ids": class_ids,
            "class_names": class_names,
            "seed": seed,
            "run_id": run_id,
            "split_method": "global_field_id_holdout",
            "feature_count": 10,
            "n_estimators": n_estimators,
        },
        model_path,
    )

    input_paths = []
    for tile in tiles:
        input_paths.extend([tile["labels"], tile["field_ids"], *tile["bands"].values()])
    input_paths = sorted(set(input_paths))

    report = {
        "schema_version": 1,
        "run_id": run_id,
        "started_at": started_at.isoformat(),
        "completed_at": completed_at.isoformat(),
        "git_revision": git_revision(),
        "dependency_versions": dependency_versions(),
        "evaluation_duration_ms": round(duration_ms, 3),
        "benchmark": "agrifieldnet-13-class-spectral-pixel-baseline",
        "scope_disclaimer": (
            "Separate benchmark only. This is not the approved five-region, six-class study, "
            "and it does not evaluate any foundation-model checkpoint."
        ),
        "dataset": "AgriFieldNet Competition v1.0",
        "dataset_license": "CC-BY-4.0",
        "dataset_manifest_sha256": sha256(manifest_path),
        "dataset_root": str(dataset_root),
        "configuration": {
            "seed": seed,
            "n_estimators": n_estimators,
            "max_pixels_per_tile": max_pixels_per_tile,
            "max_tiles": max_tiles,
            "sampling_method": "seeded_random_per_tile_without_replacement",
            "band_selection": ["B02", "B03", "B04", "B05", "B06", "B07", "B08", "B8A", "B11", "B12"],
            "missing_value_mask": "label/field zero excluded; all selected bands finite and non-zero",
        },
        "input_file_hashes": [
            {"path": str(path), "sha256": sha256(path)}
            for path in input_paths
        ],
        "model": "RandomForestClassifier spectral baseline",
        "seed": seed,
        "n_estimators": n_estimators,
        "split_method": "global field-ID holdout",
        "train_field_count": len(set(field_ids[train_mask].tolist())),
        "test_field_count": len(test_fields),
        "train_pixel_count": int(train_mask.sum()),
        "test_pixel_count": int(test_mask.sum()),
        "sample_report": sample_report,
        "metrics": metrics,
        "artifact": str(model_path),
        "artifact_sha256": sha256(model_path),
        "split_manifest": str(split_path),
        "split_manifest_sha256": sha256(split_path),
        "predictions": str(predictions_path),
        "predictions_sha256": sha256(predictions_path),
    }
    report_path = output_dir / "agrifieldnet_spectral_rf_report.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a real but separate AgriFieldNet spectral baseline.")
    parser.add_argument("dataset_root", nargs="?", type=Path)
    parser.add_argument("--config", type=Path, help="JSON benchmark configuration")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--max-pixels-per-tile", type=int)
    parser.add_argument("--n-estimators", type=int)
    parser.add_argument("--max-tiles", type=int)
    args = parser.parse_args()
    config: dict[str, Any] = {}
    if args.config:
        config = json.loads(args.config.resolve().read_text(encoding="utf-8"))
    dataset_root = args.dataset_root or Path(config.get("dataset_root", ""))
    output_dir = args.output or Path(config.get("output_dir", "ml/artifacts"))
    seed = args.seed if args.seed is not None else int(config.get("seed", 42))
    max_pixels = (
        args.max_pixels_per_tile
        if args.max_pixels_per_tile is not None
        else int(config.get("max_pixels_per_tile", 1000))
    )
    n_estimators = args.n_estimators if args.n_estimators is not None else int(config.get("n_estimators", 100))
    max_tiles = args.max_tiles if args.max_tiles is not None else config.get("max_tiles")
    if not dataset_root or str(dataset_root) == ".":
        parser.error("dataset_root or --config dataset_root is required")
    report = run_baseline(
        dataset_root.resolve(),
        output_dir.resolve(),
        seed=seed,
        max_pixels_per_tile=max_pixels,
        n_estimators=n_estimators,
        max_tiles=int(max_tiles) if max_tiles is not None else None,
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
