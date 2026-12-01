from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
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
) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict[str, Any]]:
    rng = np.random.default_rng(seed)
    features = []
    labels = []
    field_ids = []
    tile_counts: dict[str, int] = {}

    for tile in tiles:
        band_arrays = []
        with rasterio.open(tile["labels"]) as label_raster:
            label = label_raster.read(1)
        with rasterio.open(tile["field_ids"]) as field_raster:
            field = field_raster.read(1)
        for band in ("B02", "B03", "B04", "B05", "B06", "B07", "B08", "B8A", "B11", "B12"):
            with rasterio.open(tile["bands"][band]) as band_raster:
                band_arrays.append(band_raster.read(1).astype(np.float32))

        data = np.stack(band_arrays, axis=-1)
        valid = (label != 0) & (field != 0) & np.isfinite(data).all(axis=-1)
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
        tile_counts[tile["tile_id"]] = int(take)

    if not features:
        raise ValueError("No valid labeled pixels were found.")
    return (
        np.concatenate(features),
        np.concatenate(labels),
        np.concatenate(field_ids),
        {"tile_pixel_counts": tile_counts, "pixel_count": sum(tile_counts.values())},
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run_baseline(
    dataset_root: Path,
    output_dir: Path,
    seed: int = 42,
    max_pixels_per_tile: int = 1000,
    n_estimators: int = 100,
    max_tiles: int | None = None,
) -> dict[str, Any]:
    dataset_root = dataset_root.resolve()
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = dataset_root / "import-manifest.json"
    if not manifest_path.is_file():
        raise ValueError("AgriFieldNet import manifest is missing.")

    if max_tiles is not None and max_tiles < 3:
        raise ValueError("max_tiles must be at least 3 for a smoke benchmark.")
    tiles = discover_training_tiles(dataset_root, max_tiles=max_tiles)
    features, labels, field_ids, sample_report = sample_pixels(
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
    joblib.dump(
        {
            "model": model,
            "bands": ["B02", "B03", "B04", "B05", "B06", "B07", "B08", "B8A", "B11", "B12"],
            "class_ids": class_ids,
            "class_names": class_names,
            "seed": seed,
        },
        model_path,
    )

    report = {
        "schema_version": 1,
        "benchmark": "agrifieldnet-13-class-spectral-pixel-baseline",
        "scope_disclaimer": (
            "Separate benchmark only. This is not the approved five-region, six-class study, "
            "and it does not evaluate any foundation-model checkpoint."
        ),
        "dataset": "AgriFieldNet Competition v1.0",
        "dataset_license": "CC-BY-4.0",
        "dataset_manifest_sha256": sha256(manifest_path),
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
    }
    report_path = output_dir / "agrifieldnet_spectral_rf_report.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a real but separate AgriFieldNet spectral baseline.")
    parser.add_argument("dataset_root", type=Path)
    parser.add_argument("--output", type=Path, default=Path("ml/artifacts"))
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--max-pixels-per-tile", type=int, default=1000)
    parser.add_argument("--n-estimators", type=int, default=100)
    parser.add_argument("--max-tiles", type=int, default=None)
    args = parser.parse_args()
    report = run_baseline(
        args.dataset_root.resolve(),
        args.output.resolve(),
        seed=args.seed,
        max_pixels_per_tile=args.max_pixels_per_tile,
        n_estimators=args.n_estimators,
        max_tiles=args.max_tiles,
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
