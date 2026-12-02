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
from rasterio.warp import transform as transform_coordinates
from scipy.spatial import cKDTree
from sklearn.ensemble import RandomForestClassifier

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml.evaluation import multiclass_segmentation_metrics
from ml.pipeline.acquire_agrifieldnet import EXPECTED_CLASSES


BAND_PATTERN = re.compile(r"_([B][A-Z0-9]+)_10m\.tif{1,2}$", re.IGNORECASE)
ALL_CLASS_IDS = [1, 2, 3, 4, 5, 6, 8, 9, 13, 14, 15, 16, 36]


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
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, dict[str, Any], dict[str, dict[str, Any]]]:
    rng = np.random.default_rng(seed)
    features = []
    labels = []
    field_ids = []
    tile_counts: dict[str, int] = {}
    tile_ids = []
    missing_pixel_counts: dict[str, int] = {}
    field_centroids: dict[str, dict[str, Any]] = {}

    for tile in tiles:
        band_arrays = []
        with rasterio.open(tile["labels"]) as label_raster:
            label = label_raster.read(1)
            label_profile = (label_raster.width, label_raster.height, label_raster.crs, label_raster.transform)
            label_crs = label_raster.crs
            label_transform = label_raster.transform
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
        rows, columns = np.nonzero(valid)
        if len(rows):
            valid_fields = field[valid].astype(np.int64)
            unique_fields, inverse = np.unique(valid_fields, return_inverse=True)
            counts = np.bincount(inverse)
            mean_rows = np.bincount(inverse, weights=rows) / counts
            mean_columns = np.bincount(inverse, weights=columns) / counts
            x_coords, y_coords = rasterio.transform.xy(
                label_transform, mean_rows.tolist(), mean_columns.tolist(), offset="center",
            )
            if label_crs:
                x_coords, y_coords = transform_coordinates(
                    label_crs, "EPSG:6933", x_coords, y_coords,
                )
                for field_value, x_coord, y_coord, count in zip(
                    unique_fields, x_coords, y_coords, counts,
                ):
                    key = str(int(field_value))
                    entry = field_centroids.setdefault(
                        key, {"crs": "EPSG:6933", "weighted_x": 0.0, "weighted_y": 0.0, "pixel_count": 0},
                    )
                    entry["weighted_x"] += float(x_coord) * int(count)
                    entry["weighted_y"] += float(y_coord) * int(count)
                    entry["pixel_count"] += int(count)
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
    for entry in field_centroids.values():
        count = entry.pop("pixel_count")
        entry["points"] = [(
            entry.pop("weighted_x") / count,
            entry.pop("weighted_y") / count,
        )]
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
        field_centroids,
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


def field_kfold(field_ids: np.ndarray, n_splits: int, seed: int) -> list[tuple[np.ndarray, np.ndarray]]:
    if n_splits < 2:
        raise ValueError("n_splits must be at least 2.")
    unique_fields = np.unique(field_ids)
    if len(unique_fields) < n_splits:
        raise ValueError(f"At least {n_splits} field IDs are required.")
    rng = np.random.default_rng(seed)
    shuffled_fields = unique_fields.copy()
    rng.shuffle(shuffled_fields)
    field_folds = np.array_split(shuffled_fields, n_splits)
    fold_masks = []
    for test_fields in field_folds:
        test_mask = np.isin(field_ids, test_fields)
        train_mask = ~test_mask
        if not train_mask.any() or not test_mask.any():
            raise ValueError("A field K-fold produced an empty train or test partition.")
        fold_masks.append((train_mask, test_mask))
    return fold_masks


def field_bootstrap_metrics(
    predictions: np.ndarray,
    labels: np.ndarray,
    field_ids: np.ndarray,
    class_ids: list[int],
    class_names: list[str],
    n_resamples: int = 1000,
    seed: int = 42,
) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    unique_fields = np.unique(field_ids)
    if len(unique_fields) < 2:
        raise ValueError("Field bootstrap requires at least two test fields.")
    class_indexes = {class_id: index for index, class_id in enumerate(class_ids)}
    try:
        actual_indexes = np.asarray([class_indexes[value] for value in labels], dtype=np.int64)
        predicted_indexes = np.asarray([class_indexes[value] for value in predictions], dtype=np.int64)
    except KeyError as error:
        raise ValueError(f"Prediction or label value is not a declared class ID: {error.args[0]!r}.") from error
    field_indexes = np.searchsorted(unique_fields, field_ids)
    class_count = len(class_ids)
    encoded = field_indexes * class_count * class_count + actual_indexes * class_count + predicted_indexes
    field_confusions = np.bincount(
        encoded, minlength=len(unique_fields) * class_count * class_count,
    ).reshape(len(unique_fields), class_count, class_count)
    values: dict[str, list[float]] = {
        "overall_accuracy": [],
        "macro_f1_present": [],
        "macro_f1_all_13_classes": [],
        "weighted_f1": [],
        "mIoU": [],
    }

    def summarize(matrix: np.ndarray) -> dict[str, float]:
        support = matrix.sum(axis=1)
        predicted_support = matrix.sum(axis=0)
        true_positive = np.diag(matrix)
        denominators = support + predicted_support
        iou_denominators = denominators - true_positive
        f1_values = np.divide(
            2 * true_positive,
            denominators,
            out=np.zeros(class_count, dtype=np.float64),
            where=denominators > 0,
        )
        iou_values = np.divide(
            true_positive,
            iou_denominators,
            out=np.zeros(class_count, dtype=np.float64),
            where=iou_denominators > 0,
        )
        total = int(support.sum())
        present = support > 0
        union_present = iou_denominators > 0
        return {
            "overall_accuracy": float(true_positive.sum() / total),
            "macro_f1_present": float(f1_values[present].mean()),
            "macro_f1_all_13_classes": float(f1_values.mean()),
            "weighted_f1": float(np.dot(f1_values, support) / total),
            "mIoU": float(iou_values[union_present].mean()),
        }

    for _ in range(n_resamples):
        sampled_indexes = rng.integers(0, len(unique_fields), size=len(unique_fields))
        metric = summarize(field_confusions[sampled_indexes].sum(axis=0))
        for key in values:
            values[key].append(metric[key])
    def interval(samples: list[float]) -> dict[str, float | int]:
        if not samples:
            return {"lower": None, "upper": None, "valid_resamples": 0}
        ordered = np.sort(np.asarray(samples))
        return {
            "lower": float(np.quantile(ordered, 0.025)),
            "upper": float(np.quantile(ordered, 0.975)),
            "valid_resamples": len(samples),
        }
    return {
        "method": "field_id_cluster_bootstrap",
        "resampling_unit": "field_id",
        "duplicate_sampled_fields_preserve_multiplicity": True,
        "seed": seed,
        "n_resamples": n_resamples,
        "confidence_level": 0.95,
        "n_test_fields": len(unique_fields),
        "confidence_intervals": {
            name: interval(samples) for name, samples in values.items()
        },
    }


def macro_f1_variants(
    predictions: np.ndarray,
    labels: np.ndarray,
) -> dict[str, Any]:
    all_class_ids = ALL_CLASS_IDS
    all_names = [EXPECTED_CLASSES[value] for value in all_class_ids]
    supported_ids = sorted(
        class_id for class_id in all_class_ids
        if int(np.count_nonzero(labels == class_id)) > 0
    )
    present_names = [EXPECTED_CLASSES[value] for value in supported_ids]
    all_metrics = multiclass_segmentation_metrics(
        predictions, labels, all_class_ids, all_names,
    )
    support_by_id = {item["class_id"]: item["support"] for item in all_metrics["class_metrics"]}
    f1_by_id = {item["class_id"]: item["f1"] for item in all_metrics["class_metrics"]}
    present_f1 = [f1_by_id[class_id] or 0.0 for class_id in supported_ids]
    all_f1 = [f1_by_id[class_id] or 0.0 for class_id in all_class_ids]
    return {
        "present_classes": {
            "macro_f1": float(np.mean(present_f1)) if present_f1 else None,
            "class_ids": supported_ids,
            "class_names": present_names,
            "class_support": {str(class_id): support_by_id[class_id] for class_id in supported_ids},
        },
        "all_13_classes": {
            "macro_f1": float(np.mean(all_f1)),
            "class_ids": all_class_ids,
            "class_names": all_names,
            "class_support": {str(class_id): support_by_id[class_id] for class_id in all_class_ids},
        },
        "choice": (
            "Present-class macro F1 averages classes with positive ground-truth support, assigning "
            "zero F1 when such a class has no true positives. All-13-class macro F1 averages all "
            "13 source classes and assigns zero F1 to classes with zero support and zero predictions."
        ),
    }


def field_adjacency_report(
    field_centroids: dict[str, dict[str, Any]],
    train_field_ids: list[int],
    test_field_ids: list[int],
) -> dict[str, Any]:
    train_points = []
    test_points = []
    common_crs = None
    for field_id in train_field_ids:
        entry = field_centroids.get(str(field_id))
        if entry and entry["points"]:
            points = np.asarray(entry["points"], dtype=np.float64)
            train_points.append(("{}:{}".format(entry["crs"], int(field_id)), points.mean(axis=0)))
            common_crs = common_crs or entry["crs"]
    for field_id in test_field_ids:
        entry = field_centroids.get(str(field_id))
        if entry and entry["points"]:
            points = np.asarray(entry["points"], dtype=np.float64)
            test_points.append(("{}:{}".format(entry["crs"], int(field_id)), points.mean(axis=0)))
            common_crs = common_crs or entry["crs"]
    nearest_distance = None
    if train_points and test_points and common_crs:
        test_tree = cKDTree(np.asarray([point for _, point in test_points], dtype=np.float64))
        distances, _ = test_tree.query(
            np.asarray([point for _, point in train_points], dtype=np.float64),
            k=1,
        )
        nearest_distance = float(np.min(distances))
    return {
        "method": "nearest_field_centroid_distance_in_equal_area_epsg6933",
        "classification": "field-level holdout",
        "common_crs": common_crs,
        "train_field_centroids_available": len(train_points),
        "test_field_centroids_available": len(test_points),
        "nearest_train_test_centroid_distance": nearest_distance,
        "distance_units": "metres" if common_crs == "EPSG:6933" else "unavailable",
        "field_id_separation_sufficient_for_spatial_generalization": False,
        "spatial_generalization_claim": "NOT_SUPPORTED",
        "interpretation": (
            "Centroid distance is a proximity diagnostic only; it is not field-boundary distance, "
            "and field-ID separation alone does not demonstrate spatial independence."
        ),
    }


def add_baseline_macro_f1_metrics(
    metrics: dict[str, Any],
    variants: dict[str, Any],
) -> dict[str, Any]:
    metrics["macro_f1"] = variants["present_classes"]["macro_f1"]
    metrics["macro_f1_present_classes"] = variants["present_classes"]["macro_f1"]
    metrics["macro_f1_all_13_classes"] = variants["all_13_classes"]["macro_f1"]
    metrics["macro_f1_definition"] = variants["choice"]
    return metrics


def run_baseline(
    dataset_root: Path,
    output_dir: Path,
    seed: int = 42,
    max_pixels_per_tile: int = 1000,
    n_estimators: int = 100,
    max_tiles: int | None = None,
    n_splits: int = 5,
) -> dict[str, Any]:
    started_at = datetime.now(timezone.utc)
    started_ns = time.perf_counter_ns()
    run_id = str(uuid.uuid4())
    dataset_root = dataset_root.resolve()
    output_dir = output_dir.resolve()
    manifest_path = dataset_root / "import-manifest.json"
    if not manifest_path.is_file():
        raise ValueError("AgriFieldNet import manifest is missing.")
    try:
        dataset_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"AgriFieldNet import manifest is unreadable: {error}") from error
    dataset_source = dataset_manifest.get("source") or {}
    dataset_inventory = dataset_manifest.get("inventory") or {}
    if dataset_source.get("license") != "CC-BY-4.0":
        raise ValueError("AgriFieldNet manifest does not verify the expected CC-BY-4.0 license.")
    dataset_size_bytes = dataset_inventory.get("total_bytes")
    if not isinstance(dataset_size_bytes, int) or dataset_size_bytes <= 0:
        raise ValueError("AgriFieldNet manifest must report a positive inventory size before evaluation.")
    if n_splits < 5:
        raise ValueError("The baseline requires at least five grouped field-ID folds.")

    if max_tiles is not None and max_tiles < 3:
        raise ValueError("max_tiles must be at least 3 for a smoke benchmark.")
    tiles = discover_training_tiles(dataset_root, max_tiles=max_tiles)
    features, labels, field_ids, tile_ids, sample_report, field_centroids = sample_pixels(
        dataset_root, tiles, max_pixels=max_pixels_per_tile, seed=seed,
    )

    unique_fields = np.unique(field_ids)
    if len(unique_fields) < n_splits:
        raise ValueError(f"At least {n_splits} sampled field-ID groups are required for grouped cross-validation.")
    evaluation_status = "SMOKE_TEST" if max_tiles is not None else "CROSS_VALIDATED_BASELINE"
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
    class_ids = ALL_CLASS_IDS
    class_names = [EXPECTED_CLASSES.get(value, f"class-{value}") for value in class_ids]
    holdout_metrics = multiclass_segmentation_metrics(
        predictions=predictions,
        labels=labels[test_mask],
        class_ids=class_ids,
        class_names=class_names,
    )
    holdout_macro_variants = macro_f1_variants(predictions, labels[test_mask])
    add_baseline_macro_f1_metrics(holdout_metrics, holdout_macro_variants)
    holdout_bootstrap = field_bootstrap_metrics(
        predictions=predictions,
        labels=labels[test_mask],
        field_ids=field_ids[test_mask],
        class_ids=class_ids,
        class_names=class_names,
        n_resamples=1000,
        seed=seed,
    )

    fold_results = []
    fold_masks = field_kfold(field_ids, n_splits=n_splits, seed=seed)
    oof_predictions = np.full(labels.shape, -1, dtype=np.int64)
    oof_assigned = np.zeros(labels.shape, dtype=bool)
    for fold_index, (fold_train_mask, fold_test_mask) in enumerate(fold_masks):
        fold_model = RandomForestClassifier(
            n_estimators=n_estimators,
            max_depth=None,
            n_jobs=-1,
            random_state=seed,
            class_weight="balanced",
        )
        fold_model.fit(features[fold_train_mask], labels[fold_train_mask])
        fold_predictions = fold_model.predict(features[fold_test_mask])
        oof_predictions[fold_test_mask] = fold_predictions
        oof_assigned[fold_test_mask] = True
        fold_metrics = multiclass_segmentation_metrics(
            fold_predictions,
            labels[fold_test_mask],
            class_ids,
            class_names,
        )
        fold_macro_variants = macro_f1_variants(fold_predictions, labels[fold_test_mask])
        add_baseline_macro_f1_metrics(fold_metrics, fold_macro_variants)
        fold_results.append({
            "fold": fold_index,
            "train_fields": sorted(int(value) for value in np.unique(field_ids[fold_train_mask]).tolist()),
            "test_fields": sorted(int(value) for value in np.unique(field_ids[fold_test_mask]).tolist()),
            "train_field_count": int(len(np.unique(field_ids[fold_train_mask]))),
            "test_field_count": int(len(np.unique(field_ids[fold_test_mask]))),
            "train_pixel_count": int(fold_train_mask.sum()),
            "test_pixel_count": int(fold_test_mask.sum()),
            "present_class_support": {
                str(item["class_id"]): item["support"]
                for item in fold_metrics["class_metrics"]
                if item["support"] > 0
            },
            "per_class_support_all_13": {
                str(item["class_id"]): item["support"]
                for item in fold_metrics["class_metrics"]
            },
            "macro_f1_variants": fold_macro_variants,
            "overall_accuracy": fold_metrics["overall_accuracy"],
            "macro_f1_present": fold_macro_variants["present_classes"]["macro_f1"],
            "macro_f1_all_13_classes": fold_macro_variants["all_13_classes"]["macro_f1"],
            "weighted_f1": fold_metrics["weighted_f1"],
            "mIoU": fold_metrics["mIoU"],
            "field_adjacency": field_adjacency_report(
                field_centroids,
                sorted(int(value) for value in np.unique(field_ids[fold_train_mask]).tolist()),
                sorted(int(value) for value in np.unique(field_ids[fold_test_mask]).tolist()),
            ),
        })

    if not oof_assigned.all():
        raise RuntimeError("Cross-validation did not generate exactly one out-of-fold prediction per sampled pixel.")

    def mean_std(key: str) -> dict[str, float]:
        fold_values = np.asarray([item[key] for item in fold_results], dtype=np.float64)
        return {
            "mean": float(fold_values.mean()),
            "std": float(fold_values.std(ddof=1)) if len(fold_values) > 1 else 0.0,
        }

    cross_validation_bootstrap = field_bootstrap_metrics(
        predictions=oof_predictions,
        labels=labels,
        field_ids=field_ids,
        class_ids=class_ids,
        class_names=class_names,
        n_resamples=1000,
        seed=seed,
    )
    cross_validation = {
        "method": f"grouped_{n_splits}_fold_field_id",
        "n_splits": n_splits,
        "seed": seed,
        "folds": fold_results,
        "summary": {
            "overall_accuracy": mean_std("overall_accuracy"),
            "macro_f1_present": mean_std("macro_f1_present"),
            "macro_f1_all_13_classes": mean_std("macro_f1_all_13_classes"),
            "weighted_f1": mean_std("weighted_f1"),
            "mIoU": mean_std("mIoU"),
        },
        "field_bootstrap": cross_validation_bootstrap,
        "status": "CROSS_VALIDATED_FIELD_LEVEL",
        "scope": "field-level cross-validation; not spatial generalization",
    }

    if evaluation_status == "CROSS_VALIDATED_BASELINE":
        metrics = multiclass_segmentation_metrics(
            predictions=oof_predictions,
            labels=labels,
            class_ids=class_ids,
            class_names=class_names,
        )
        macro_variants = macro_f1_variants(oof_predictions, labels)
        add_baseline_macro_f1_metrics(metrics, macro_variants)
        bootstrap = cross_validation_bootstrap
    else:
        metrics = holdout_metrics
        macro_variants = holdout_macro_variants
        bootstrap = holdout_bootstrap

    if (output_dir / "agrifieldnet_spectral_rf_report.json").exists():
        output_dir = output_dir / "runs" / run_id
    output_dir.mkdir(parents=True, exist_ok=True)
    model_path = output_dir / "agrifieldnet_spectral_rf.joblib"
    import joblib
    completed_at = datetime.now(timezone.utc)
    duration_ms = (time.perf_counter_ns() - started_ns) / 1_000_000
    train_field_ids = sorted(int(value) for value in np.unique(field_ids[train_mask]).tolist())
    test_field_ids = sorted(int(value) for value in test_fields)
    holdout_split_manifest = {
        "run_id": run_id,
        "method": "field-level holdout",
        "seed": seed,
        "train_field_ids": train_field_ids,
        "test_field_ids": test_field_ids,
        "field_overlap": sorted(set(train_field_ids) & set(test_field_ids)),
        "train_field_count": len(train_field_ids),
        "test_field_count": len(test_field_ids),
    }
    holdout_split_path = output_dir / "agrifieldnet_field_holdout_split.json"
    holdout_split_path.write_text(
        json.dumps(holdout_split_manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    cross_validation_split_manifest = {
        "run_id": run_id,
        "method": cross_validation["method"],
        "seed": seed,
        "folds": [{
            "fold": fold["fold"],
            "train_field_ids": fold["train_fields"],
            "test_field_ids": fold["test_fields"],
            "field_overlap": sorted(set(fold["train_fields"]) & set(fold["test_fields"])),
        } for fold in fold_results],
    }
    split_path = output_dir / "agrifieldnet_grouped_field_id_cv_split.json"
    split_path.write_text(
        json.dumps(cross_validation_split_manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    predictions_path = output_dir / "agrifieldnet_test_predictions.npz"
    np.savez(
        predictions_path,
        labels=labels[test_mask],
        predictions=predictions,
        field_ids=field_ids[test_mask],
        tile_ids=tile_ids[test_mask],
    )
    cross_validation_predictions_path = output_dir / "agrifieldnet_cross_validation_predictions.npz"
    np.savez(
        cross_validation_predictions_path,
        labels=labels,
        predictions=oof_predictions,
        field_ids=field_ids,
        tile_ids=tile_ids,
    )

    joblib.dump(
        {
            "model": model,
            "bands": ["B02", "B03", "B04", "B05", "B06", "B07", "B08", "B8A", "B11", "B12"],
            "class_ids": class_ids,
            "class_names": class_names,
            "seed": seed,
            "run_id": run_id,
            "evaluation_status": "SECONDARY_FIELD_HOLDOUT_MODEL",
            "split_method": "field-level holdout",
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
        "evaluation_status": evaluation_status,
        "evaluation_label": (
            "smoke test" if evaluation_status == "SMOKE_TEST" else "cross-validated baseline"
        ),
        "scope_disclaimer": (
            "Separate benchmark only. This is not the approved five-region, six-class study, "
            "and it does not evaluate any foundation-model checkpoint."
        ),
        "dataset": "AgriFieldNet Competition v1.0",
        "dataset_license": "CC-BY-4.0",
        "dataset_license_verified": True,
        "dataset_inventory_bytes": dataset_size_bytes,
        "dataset_inventory_gib": round(dataset_size_bytes / 1024**3, 3),
        "dataset_manifest_sha256": sha256(manifest_path),
        "dataset_root": str(dataset_root),
        "training_tile_count": len(tiles),
        "all_available_training_tiles_used": max_tiles is None,
        "configuration": {
            "seed": seed,
            "n_estimators": n_estimators,
            "max_pixels_per_tile": max_pixels_per_tile,
            "max_tiles": max_tiles,
            "n_splits": n_splits,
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
        "split_method": cross_validation["method"],
        "split_scope": "field-level cross-validation, not spatial generalization",
        "train_field_count": len(train_field_ids) if evaluation_status == "SMOKE_TEST" else None,
        "test_field_count": len(test_field_ids) if evaluation_status == "SMOKE_TEST" else int(len(unique_fields)),
        "train_pixel_count": int(train_mask.sum()) if evaluation_status == "SMOKE_TEST" else None,
        "test_pixel_count": int(test_mask.sum()) if evaluation_status == "SMOKE_TEST" else int(len(labels)),
        "cross_validation_field_count": int(len(unique_fields)),
        "cross_validation_sample_count": int(len(labels)),
        "sample_report": sample_report,
        "metrics": metrics,
        "macro_f1_variants": macro_variants,
        "holdout_diagnostic": {
            "classification": "field-level holdout",
            "evaluation_status": "SMOKE_TEST" if evaluation_status == "SMOKE_TEST" else "SECONDARY_DIAGNOSTIC",
            "train_field_count": len(train_field_ids),
            "test_field_count": len(test_field_ids),
            "train_pixel_count": int(train_mask.sum()),
            "test_pixel_count": int(test_mask.sum()),
            "metrics": holdout_metrics,
            "macro_f1_variants": holdout_macro_variants,
            "field_bootstrap": holdout_bootstrap,
            "split_manifest": str(holdout_split_path),
            "predictions": str(predictions_path),
            "interpretation": "Field-ID separation is not evidence of spatial generalization.",
        },
        "field_bootstrap": bootstrap,
        "field_adjacency": field_adjacency_report(
            field_centroids,
            train_field_ids,
            test_field_ids,
        ),
        "cross_validation": cross_validation,
        "artifact": str(model_path),
        "artifact_sha256": sha256(model_path),
        "artifact_scope": "Model fitted on the secondary field-level holdout training partition; not a cross-validation fold model.",
        "split_manifest": str(split_path),
        "split_manifest_sha256": sha256(split_path),
        "field_holdout_split_manifest": str(holdout_split_path),
        "field_holdout_split_manifest_sha256": sha256(holdout_split_path),
        "predictions": str(predictions_path),
        "predictions_sha256": sha256(predictions_path),
        "cross_validation_predictions": str(cross_validation_predictions_path),
        "cross_validation_predictions_sha256": sha256(cross_validation_predictions_path),
    }
    report_path = output_dir / "agrifieldnet_spectral_rf_report.json"
    report["report_path"] = str(report_path)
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
    parser.add_argument("--n-splits", type=int)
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
    n_splits = args.n_splits if args.n_splits is not None else int(config.get("n_splits", 5))
    if not dataset_root or str(dataset_root) == ".":
        parser.error("dataset_root or --config dataset_root is required")
    dataset_root = dataset_root.expanduser().resolve()
    manifest_path = dataset_root / "import-manifest.json"
    if not manifest_path.is_file():
        parser.error(f"AgriFieldNet import manifest is missing: {manifest_path}")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        parser.error(f"AgriFieldNet import manifest is unreadable: {error}")
    source = manifest.get("source") or {}
    inventory = manifest.get("inventory") or {}
    if source.get("license") != "CC-BY-4.0":
        parser.error("AgriFieldNet import manifest does not verify CC-BY-4.0.")
    if not isinstance(inventory.get("total_bytes"), int) or inventory["total_bytes"] <= 0:
        parser.error("AgriFieldNet import manifest does not report a positive inventory size.")
    print(json.dumps({
        "preflight": "PASSED",
        "dataset": "AgriFieldNet Competition v1.0",
        "dataset_license": source["license"],
        "dataset_inventory_bytes": inventory["total_bytes"],
        "dataset_inventory_gib": round(inventory["total_bytes"] / 1024**3, 3),
        "all_available_training_tiles": len([
            path for path in (dataset_root / "train_labels").glob("*_labels_train_*.tif*")
            if "_field_ids" not in path.name
        ]),
        "download_started": False,
    }, indent=2), flush=True)
    report = run_baseline(
        dataset_root,
        output_dir.resolve(),
        seed=seed,
        max_pixels_per_tile=max_pixels,
        n_estimators=n_estimators,
        max_tiles=int(max_tiles) if max_tiles is not None else None,
        n_splits=n_splits,
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
