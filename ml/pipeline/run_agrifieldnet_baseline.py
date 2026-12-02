from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import subprocess
import traceback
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
SOURCE_BAND_PATTERN = re.compile(
    r"_([0-9a-f]{5})_([B][A-Z0-9]+)_10m\.tif{1,2}$",
    re.IGNORECASE,
)
ALL_CLASS_IDS = [1, 2, 3, 4, 5, 6, 8, 9, 13, 14, 15, 16, 36]


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(path.name + ".tmp")
    with temporary_path.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, indent=2, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary_path, path)


def atomic_save_npy(path: Path, array: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(path.name + ".tmp")
    with temporary_path.open("wb") as stream:
        np.save(stream, array, allow_pickle=False)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary_path, path)


def atomic_save_npz(path: Path, **arrays: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(path.name + ".tmp")
    with temporary_path.open("wb") as stream:
        np.savez(stream, **arrays)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary_path, path)


def log_progress(progress_path: Path, run_id: str, event: str, **details: Any) -> dict[str, Any]:
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "run_id": run_id,
        "event": event,
        **details,
    }
    progress_path.parent.mkdir(parents=True, exist_ok=True)
    with progress_path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(record, sort_keys=True) + "\n")
        stream.flush()
    print(json.dumps(record, sort_keys=True), flush=True)
    return record


def field_stratified_sample_indices(
    field_ids: np.ndarray,
    max_pixels_per_field: int | None,
    seed: int,
    labels: np.ndarray | None = None,
) -> np.ndarray:
    if max_pixels_per_field is None:
        return np.arange(len(field_ids), dtype=np.int64)
    if max_pixels_per_field < 1:
        raise ValueError("max_pixels_per_field must be at least 1.")
    if len(field_ids) == 0:
        return np.asarray([], dtype=np.int64)
    if labels is not None and len(labels) != len(field_ids):
        raise ValueError("labels and field_ids must have matching lengths.")

    order = np.argsort(field_ids, kind="stable")
    sorted_fields = field_ids[order]
    starts = np.r_[0, np.flatnonzero(sorted_fields[1:] != sorted_fields[:-1]) + 1]
    ends = np.r_[starts[1:], len(order)]
    rng = np.random.default_rng(seed)
    selected: list[np.ndarray] = []
    for start, end in zip(starts, ends):
        group_indices = order[start:end]
        if len(group_indices) > max_pixels_per_field:
            if labels is None:
                group_indices = rng.choice(group_indices, size=max_pixels_per_field, replace=False)
            else:
                class_values, class_counts = np.unique(labels[group_indices], return_counts=True)
                if max_pixels_per_field < len(class_values):
                    class_probabilities = class_counts / class_counts.sum()
                    chosen_classes = rng.choice(
                        len(class_values),
                        size=max_pixels_per_field,
                        replace=False,
                        p=class_probabilities,
                    )
                    allocations = np.zeros(len(class_values), dtype=np.int64)
                    allocations[chosen_classes] = 1
                else:
                    allocations = np.ones(len(class_values), dtype=np.int64)
                    remaining = max_pixels_per_field - len(class_values)
                    weights = np.maximum(class_counts - 1, 0)
                    while remaining and weights.sum():
                        proportions = remaining * weights / weights.sum()
                        additions = np.minimum(np.floor(proportions).astype(np.int64), class_counts - allocations)
                        if additions.sum() == 0:
                            eligible = np.flatnonzero(class_counts > allocations)
                            order_by_remainder = eligible[
                                np.argsort(proportions[eligible] - np.floor(proportions[eligible]))[::-1]
                            ]
                            additions[order_by_remainder[0]] = 1
                        allocations += additions
                        remaining -= int(additions.sum())
                        weights = np.maximum(class_counts - allocations, 0)
                class_samples = []
                group_labels = labels[group_indices]
                for class_index, class_value in enumerate(class_values):
                    allocation = int(allocations[class_index])
                    if allocation:
                        class_indices = group_indices[group_labels == class_value]
                        class_samples.append(
                            rng.choice(class_indices, size=allocation, replace=False)
                        )
                group_indices = np.concatenate(class_samples)
        selected.append(np.asarray(group_indices, dtype=np.int64))
    return np.sort(np.concatenate(selected))


def run_worker_with_timeout(command: list[str], timeout_seconds: float, log_path: Path) -> float:
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be greater than zero.")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    with log_path.open("ab") as log_stream:
        process = subprocess.Popen(
            command,
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=log_stream,
            stderr=subprocess.STDOUT,
        )
        try:
            return_code = process.wait(timeout=timeout_seconds)
        except subprocess.TimeoutExpired as error:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            raise TimeoutError(
                f"Worker exceeded its {timeout_seconds:g}-second timeout; log: {log_path}"
            ) from error
    elapsed = time.perf_counter() - started
    if return_code != 0:
        log_tail = log_path.read_text(encoding="utf-8", errors="replace")[-4000:]
        raise RuntimeError(
            f"Worker exited with code {return_code}; log: {log_path}\n{log_tail}"
        )
    return elapsed


def run_fold_worker(task_path: Path) -> None:
    task = json.loads(task_path.read_text(encoding="utf-8"))
    try:
        features = np.load(task["features_path"], mmap_mode="r", allow_pickle=False)
        labels = np.load(task["labels_path"], mmap_mode="r", allow_pickle=False)
        field_ids = np.load(task["field_ids_path"], mmap_mode="r", allow_pickle=False)
        test_mask = np.isin(field_ids, np.asarray(task["test_fields"], dtype=field_ids.dtype))
        train_mask = ~test_mask
        if not train_mask.any() or not test_mask.any():
            raise ValueError(f"Fold {task['fold_index']} produced an empty partition.")

        model = RandomForestClassifier(
            n_estimators=task["n_estimators"],
            max_depth=None,
            n_jobs=task["n_jobs"],
            random_state=task["seed"],
            class_weight="balanced",
        )
        from joblib import parallel_backend
        with parallel_backend("threading", n_jobs=task["n_jobs"]):
            model.fit(features[train_mask], labels[train_mask])
            predictions = model.predict(features[test_mask])

        atomic_save_npz(
            Path(task["result_path"]),
            run_fingerprint=np.asarray(task["run_fingerprint"]),
            fold_index=np.asarray(task["fold_index"], dtype=np.int64),
            test_indices=np.flatnonzero(test_mask),
            predictions=predictions,
        )
        if task.get("model_path"):
            import joblib
            model_path = Path(task["model_path"])
            model_path.parent.mkdir(parents=True, exist_ok=True)
            temporary_model_path = model_path.with_name(model_path.name + ".tmp")
            joblib.dump({"model": model, **task.get("model_metadata", {})}, temporary_model_path)
            os.replace(temporary_model_path, model_path)
    except Exception:
        error_path = Path(task["error_path"])
        error_path.write_text(traceback.format_exc(), encoding="utf-8")
        raise


def _load_or_run_fold(
    *,
    run_id: str,
    run_fingerprint: str,
    checkpoint_dir: Path,
    progress_path: Path,
    features_path: Path,
    labels_path: Path,
    field_ids_path: Path,
    test_fields: list[int],
    expected_test_indices: np.ndarray,
    fold_index: int,
    seed: int,
    n_estimators: int,
    n_jobs: int,
    timeout_seconds: int,
    checkpoint_name: str,
    resume: bool,
    model_path: Path | None = None,
    model_metadata: dict[str, Any] | None = None,
) -> tuple[np.ndarray, float]:
    checkpoint_path = checkpoint_dir / f"{checkpoint_name}.npz"
    checkpoint_json = checkpoint_dir / f"{checkpoint_name}.json"
    if checkpoint_path.exists():
        if not resume:
            raise ValueError(f"Checkpoint exists; pass --resume to reuse it: {checkpoint_path}")
        if model_path and not model_path.is_file():
            checkpoint_path.unlink()
            if checkpoint_json.exists():
                checkpoint_json.unlink()
        else:
            with np.load(checkpoint_path, allow_pickle=False) as checkpoint:
                if str(checkpoint["run_fingerprint"].item()) != run_fingerprint:
                    raise ValueError(f"Checkpoint fingerprint mismatch: {checkpoint_path}")
                if int(checkpoint["fold_index"].item()) != fold_index:
                    raise ValueError(f"Checkpoint fold mismatch: {checkpoint_path}")
                if not np.array_equal(checkpoint["test_indices"], expected_test_indices):
                    raise ValueError(f"Checkpoint test samples do not match the current split: {checkpoint_path}")
                predictions = checkpoint["predictions"].copy()
            elapsed = 0.0
            if checkpoint_json.is_file():
                saved = json.loads(checkpoint_json.read_text(encoding="utf-8"))
                elapsed = float(saved.get("elapsed_seconds", 0.0))
            log_progress(
                progress_path,
                run_id,
                "fold_checkpoint_loaded",
                checkpoint_name=checkpoint_name,
                fold=fold_index,
                elapsed_seconds=elapsed,
            )
            return predictions, elapsed

    pending_result = checkpoint_dir / f".{checkpoint_name}.pending.npz"
    pending_model = checkpoint_dir / f".{checkpoint_name}.pending.joblib" if model_path else None
    task_path = checkpoint_dir / f"{checkpoint_name}-task.json"
    worker_log = checkpoint_dir / f"{checkpoint_name}-worker.log"
    error_path = checkpoint_dir / f"{checkpoint_name}-worker-error.txt"
    for stale_path in (pending_result, pending_model, error_path):
        if stale_path and stale_path.exists():
            stale_path.unlink()
    task = {
        "run_id": run_id,
        "run_fingerprint": run_fingerprint,
        "features_path": str(features_path),
        "labels_path": str(labels_path),
        "field_ids_path": str(field_ids_path),
        "test_fields": test_fields,
        "fold_index": fold_index,
        "seed": seed,
        "n_estimators": n_estimators,
        "n_jobs": n_jobs,
        "result_path": str(pending_result),
        "model_path": str(pending_model) if pending_model else None,
        "model_metadata": model_metadata or {},
        "error_path": str(error_path),
    }
    atomic_write_json(task_path, task)
    log_progress(
        progress_path,
        run_id,
        "fold_started",
        checkpoint_name=checkpoint_name,
        fold=fold_index,
        train_sample_count=int(np.load(labels_path, mmap_mode="r", allow_pickle=False).shape[0] - len(expected_test_indices)),
        test_sample_count=int(len(expected_test_indices)),
        n_estimators=n_estimators,
        n_jobs=n_jobs,
        timeout_seconds=timeout_seconds,
    )
    command = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--fold-worker",
        str(task_path),
    ]
    try:
        elapsed = run_worker_with_timeout(command, timeout_seconds, worker_log)
    except TimeoutError:
        log_progress(
            progress_path,
            run_id,
            "fold_timed_out",
            checkpoint_name=checkpoint_name,
            fold=fold_index,
            timeout_seconds=timeout_seconds,
            worker_log=str(worker_log),
        )
        raise
    if not pending_result.is_file():
        detail = error_path.read_text(encoding="utf-8") if error_path.is_file() else "worker output missing"
        raise RuntimeError(f"Fold worker did not produce its checkpoint: {detail}")
    with np.load(pending_result, allow_pickle=False) as result:
        if str(result["run_fingerprint"].item()) != run_fingerprint:
            raise ValueError("Fold worker returned a result for a different run.")
        if int(result["fold_index"].item()) != fold_index:
            raise ValueError("Fold worker returned a result for a different fold.")
        test_indices = result["test_indices"].copy()
        predictions = result["predictions"].copy()
    if not np.array_equal(test_indices, expected_test_indices):
        raise ValueError("Fold worker returned predictions for an unexpected test partition.")
    if len(predictions) != len(expected_test_indices):
        raise ValueError("Fold worker returned a mismatched prediction count.")
    os.replace(pending_result, checkpoint_path)
    if model_path and pending_model and pending_model.is_file():
        os.replace(pending_model, model_path)
    elif model_path:
        raise RuntimeError("Fold worker did not produce the requested model artifact.")
    atomic_write_json(
        checkpoint_json,
        {
            "run_id": run_id,
            "run_fingerprint": run_fingerprint,
            "fold": fold_index,
            "elapsed_seconds": round(elapsed, 3),
            "test_fields": test_fields,
            "test_sample_count": len(expected_test_indices),
        },
    )
    log_progress(
        progress_path,
        run_id,
        "fold_worker_completed",
        checkpoint_name=checkpoint_name,
        fold=fold_index,
        elapsed_seconds=round(elapsed, 3),
    )
    return predictions, elapsed


def tile_id_from_label(path: Path) -> str:
    match = re.search(r"_([0-9a-f]{5})\.tif{1,2}$", path.name, re.IGNORECASE)
    if not match:
        raise ValueError(f"Cannot determine tile ID from label path: {path}")
    return match.group(1).lower()


def discover_training_tiles(
    root: Path,
    max_tiles: int | None = None,
    progress_callback: Any = None,
) -> list[dict[str, Any]]:
    label_dir = root / "train_labels"
    source_dir = root / "source"
    if not label_dir.is_dir() or not source_dir.is_dir():
        raise ValueError("AgriFieldNet root must contain source/ and train_labels/")

    band_index: dict[str, dict[str, list[Path]]] = defaultdict(lambda: defaultdict(list))
    scanned_files = 0
    for source_path in source_dir.rglob("*"):
        if not source_path.is_file() or source_path.suffix.lower() not in {".tif", ".tiff"}:
            continue
        scanned_files += 1
        match = SOURCE_BAND_PATTERN.search(source_path.name)
        if match:
            tile_id, band = match.groups()
            band_index[tile_id.lower()][band.upper()].append(source_path)
        if progress_callback and scanned_files % 5000 == 0:
            progress_callback(
                "source_index_progress",
                source_raster_count=scanned_files,
            )
    if progress_callback:
        progress_callback(
            "source_index_completed",
            source_raster_count=scanned_files,
            tile_count=len(band_index),
        )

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
            candidates = band_index.get(tile_id, {}).get(band, [])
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
    max_pixels_per_field: int | None = None,
    progress_callback: Any = None,
    location_sink: dict[str, np.ndarray] | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, dict[str, Any], dict[str, dict[str, Any]]]:
    """Sample labeled pixels. When ``location_sink`` is a dict it receives aligned
    ``rows``/``cols`` arrays (tile pixel coordinates); sampling itself is unchanged."""
    rng = np.random.default_rng(seed)
    features = []
    pixel_rows: list[np.ndarray] = []
    pixel_cols: list[np.ndarray] = []
    labels = []
    field_ids = []
    tile_counts: dict[str, int] = {}
    tile_ids = []
    missing_pixel_counts: dict[str, int] = {}
    field_centroids: dict[str, dict[str, Any]] = {}

    sampling_started = time.perf_counter()
    for tile_index, tile in enumerate(tiles, start=1):
        tile_started = time.perf_counter()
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
        pixel_rows.append(rows[selected])
        pixel_cols.append(columns[selected])
        labels.append(y[selected])
        field_ids.append(f[selected])
        tile_ids.extend([tile["tile_id"]] * int(take))
        tile_counts[tile["tile_id"]] = int(take)
        if progress_callback:
            progress_callback(
                "tile_sampled",
                tiles_processed=tile_index,
                tiles_total=len(tiles),
                tile_id=tile["tile_id"],
                tile_elapsed_seconds=round(time.perf_counter() - tile_started, 3),
                sampling_elapsed_seconds=round(time.perf_counter() - sampling_started, 3),
            )

    if not features:
        raise ValueError("No valid labeled pixels were found.")
    for entry in field_centroids.values():
        count = entry.pop("pixel_count")
        entry["points"] = [(
            entry.pop("weighted_x") / count,
            entry.pop("weighted_y") / count,
        )]
    features_array = np.concatenate(features)
    labels_array = np.concatenate(labels)
    field_ids_array = np.concatenate(field_ids)
    tile_ids_array = np.asarray(tile_ids)
    pixels_before_field_cap = len(labels_array)
    selected_indices = field_stratified_sample_indices(
        field_ids_array,
        max_pixels_per_field=max_pixels_per_field,
        seed=seed + 1,
        labels=labels_array,
    )
    features_array = features_array[selected_indices]
    labels_array = labels_array[selected_indices]
    field_ids_array = field_ids_array[selected_indices]
    tile_ids_array = tile_ids_array[selected_indices]
    if location_sink is not None:
        location_sink["rows"] = np.concatenate(pixel_rows)[selected_indices].astype(np.int32)
        location_sink["cols"] = np.concatenate(pixel_cols)[selected_indices].astype(np.int32)
    selected_tile_counts: dict[str, int] = {}
    for tile_id in tile_ids_array.tolist():
        selected_tile_counts[tile_id] = selected_tile_counts.get(tile_id, 0) + 1
    field_counts = np.unique(field_ids_array, return_counts=True)[1]
    sample_report = {
        "tile_pixel_counts": selected_tile_counts,
        "missing_or_invalid_pixel_counts": missing_pixel_counts,
        "pixel_count_before_field_cap": pixels_before_field_cap,
        "pixel_count": int(len(labels_array)),
        "sampling_method": "seeded per-tile sample followed by class-stratified per-field cap",
        "max_pixels_per_tile": max_pixels,
        "max_pixels_per_field": max_pixels_per_field,
        "sampled_field_count": int(len(field_counts)),
        "max_observed_pixels_per_field": int(field_counts.max()) if len(field_counts) else 0,
    }
    return (
        features_array,
        labels_array,
        field_ids_array,
        tile_ids_array,
        sample_report,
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
    max_pixels_per_field: int | None = 100,
    n_estimators: int = 100,
    n_jobs: int = -1,
    max_tiles: int | None = None,
    n_splits: int = 5,
    fold_timeout_seconds: int = 1800,
    resume: bool = False,
    progress_log: Path | None = None,
) -> dict[str, Any]:
    started_at = datetime.now(timezone.utc)
    started_ns = time.perf_counter_ns()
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
    if max_pixels_per_tile < 1:
        raise ValueError("max_pixels_per_tile must be at least 1.")
    if max_pixels_per_field is not None and max_pixels_per_field < 1:
        raise ValueError("max_pixels_per_field must be at least 1 when set.")
    if n_estimators < 1:
        raise ValueError("n_estimators must be at least 1.")
    if n_jobs == 0 or n_jobs < -1:
        raise ValueError("n_jobs must be -1 or a positive integer.")
    if fold_timeout_seconds < 1:
        raise ValueError("fold_timeout_seconds must be at least 1.")
    if max_tiles is not None and max_tiles < 3:
        raise ValueError("max_tiles must be at least 3 for a smoke benchmark.")

    config = {
        "seed": seed,
        "max_pixels_per_tile": max_pixels_per_tile,
        "max_pixels_per_field": max_pixels_per_field,
        "n_estimators": n_estimators,
        "n_jobs": n_jobs,
        "max_tiles": max_tiles,
        "n_splits": n_splits,
        "sampling_method": "seeded per-tile sample followed by class-stratified per-field cap",
    }
    manifest_sha256 = sha256(manifest_path)
    runner_sha256 = sha256(Path(__file__).resolve())
    fingerprint_payload = {
        "dataset_root": str(dataset_root),
        "dataset_manifest_sha256": manifest_sha256,
        "runner_sha256": runner_sha256,
        "configuration": config,
    }
    run_fingerprint = hashlib.sha256(
        json.dumps(fingerprint_payload, sort_keys=True).encode("utf-8")
    ).hexdigest()
    run_id = str(uuid.uuid4())
    report_name = "agrifieldnet_spectral_rf_report.json"
    if not resume and (output_dir / report_name).exists():
        output_dir = output_dir / "runs" / run_id
    output_dir.mkdir(parents=True, exist_ok=True)
    state_path = output_dir / "cv_run_state.json"
    if resume:
        if not state_path.is_file():
            raise ValueError(f"Cannot resume without run state: {state_path}")
        state = json.loads(state_path.read_text(encoding="utf-8"))
        if state.get("run_fingerprint") != run_fingerprint:
            raise ValueError("Resume configuration or dataset manifest does not match the saved run.")
        run_id = state["run_id"]
        if state.get("started_at"):
            started_at = datetime.fromisoformat(state["started_at"])
        if state.get("status") == "COMPLETED":
            completed_report = Path(state["report_path"])
            if not completed_report.is_file():
                raise ValueError("Run is marked completed but its report is missing.")
            return json.loads(completed_report.read_text(encoding="utf-8"))
    else:
        if state_path.exists():
            raise ValueError(f"Incomplete run already exists; pass --resume to continue: {state_path}")
        state = {
            "schema_version": 1,
            "run_id": run_id,
            "run_fingerprint": run_fingerprint,
            "dataset_root": str(dataset_root),
            "dataset_manifest_sha256": manifest_sha256,
            "configuration": config,
            "fold_timeout_seconds": fold_timeout_seconds,
            "status": "INITIALIZING",
            "completed_folds": [],
            "started_at": started_at.isoformat(),
        }
        atomic_write_json(state_path, state)

    progress_path = (progress_log or output_dir / "progress.jsonl").expanduser().resolve()
    checkpoint_dir = output_dir / "checkpoints"
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = output_dir / "sample-cache"
    cache_paths = {
        "features": cache_dir / "features.npy",
        "labels": cache_dir / "labels.npy",
        "field_ids": cache_dir / "field_ids.npy",
        "tile_ids": cache_dir / "tile_ids.npy",
    }
    log_progress(
        progress_path,
        run_id,
        "run_started",
        configuration=config,
        run_fingerprint=run_fingerprint,
        resume=resume,
        fold_timeout_seconds=fold_timeout_seconds,
    )
    discovery_started = time.perf_counter()
    log_progress(progress_path, run_id, "tile_discovery_started")
    tiles = discover_training_tiles(
        dataset_root,
        max_tiles=max_tiles,
        progress_callback=lambda event, **details: log_progress(
            progress_path, run_id, event, **details
        ),
    )
    discovery_seconds = time.perf_counter() - discovery_started
    log_progress(
        progress_path,
        run_id,
        "tiles_discovered",
        tile_count=len(tiles),
        elapsed_seconds=round(discovery_seconds, 3),
    )

    sample_started = time.perf_counter()
    sample_meta_path = cache_dir / "sample_metadata.json"
    if resume and sample_meta_path.is_file():
        sample_meta = json.loads(sample_meta_path.read_text(encoding="utf-8"))
        if sample_meta.get("run_fingerprint") != run_fingerprint:
            raise ValueError("Saved sample cache does not match the current run fingerprint.")
        for key, path in cache_paths.items():
            expected_hash = sample_meta["array_sha256"].get(key)
            if not path.is_file() or sha256(path) != expected_hash:
                raise ValueError(f"Saved sample cache is missing or changed: {path}")
        features, labels, field_ids, tile_ids = (
            np.load(cache_paths[name], mmap_mode="r", allow_pickle=False)
            for name in ("features", "labels", "field_ids", "tile_ids")
        )
        sample_report = sample_meta["sample_report"]
        field_centroids = sample_meta["field_centroids"]
        sample_seconds = float(sample_meta["sampling_seconds"])
        log_progress(
            progress_path,
            run_id,
            "sample_cache_loaded",
            pixel_count=len(labels),
            sampled_field_count=len(np.unique(field_ids)),
            elapsed_seconds=round(time.perf_counter() - sample_started, 3),
        )
    else:
        def report_tile_progress(event: str, **details: Any) -> None:
            log_progress(progress_path, run_id, event, **details)

        log_progress(progress_path, run_id, "data_sampling_started", tile_count=len(tiles))
        features, labels, field_ids, tile_ids, sample_report, field_centroids = sample_pixels(
            dataset_root,
            tiles,
            max_pixels=max_pixels_per_tile,
            seed=seed,
            max_pixels_per_field=max_pixels_per_field,
            progress_callback=report_tile_progress,
        )
        sample_seconds = time.perf_counter() - sample_started
        cache_dir.mkdir(parents=True, exist_ok=True)
        array_hashes = {}
        for name, array in (
            ("features", features),
            ("labels", labels),
            ("field_ids", field_ids),
            ("tile_ids", tile_ids),
        ):
            atomic_save_npy(cache_paths[name], array)
            array_hashes[name] = sha256(cache_paths[name])
        sample_meta = {
            "run_fingerprint": run_fingerprint,
            "runner_sha256": runner_sha256,
            "array_sha256": array_hashes,
            "sample_report": sample_report,
            "field_centroids": field_centroids,
            "sampling_seconds": sample_seconds,
        }
        atomic_write_json(sample_meta_path, sample_meta)
        state["sample_cache"] = {
            "metadata_path": str(sample_meta_path),
            "array_sha256": array_hashes,
        }
        state["status"] = "SAMPLING_COMPLETED"
        atomic_write_json(state_path, state)
        log_progress(
            progress_path,
            run_id,
            "data_sampling_completed",
            tile_count=len(tiles),
            pixel_count=len(labels),
            sampled_field_count=len(np.unique(field_ids)),
            elapsed_seconds=round(sample_seconds, 3),
            sample_report=sample_report,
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

    class_ids = ALL_CLASS_IDS
    class_names = [EXPECTED_CLASSES.get(value, f"class-{value}") for value in class_ids]
    feature_cache_path = cache_paths["features"]
    label_cache_path = cache_paths["labels"]
    field_cache_path = cache_paths["field_ids"]
    model_path = output_dir / "agrifieldnet_spectral_rf.joblib"
    predictions, holdout_seconds = _load_or_run_fold(
        run_id=run_id,
        run_fingerprint=run_fingerprint,
        checkpoint_dir=checkpoint_dir,
        progress_path=progress_path,
        features_path=feature_cache_path,
        labels_path=label_cache_path,
        field_ids_path=field_cache_path,
        test_fields=sorted(int(value) for value in test_fields),
        expected_test_indices=np.flatnonzero(test_mask),
        fold_index=-1,
        seed=seed,
        n_estimators=n_estimators,
        n_jobs=n_jobs,
        timeout_seconds=fold_timeout_seconds,
        checkpoint_name="holdout",
        resume=resume,
        model_path=model_path,
        model_metadata={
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
    )
    state["holdout_elapsed_seconds"] = round(holdout_seconds, 3)
    state["status"] = "HOLDOUT_COMPLETED"
    atomic_write_json(state_path, state)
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
        fold_test_fields = sorted(
            int(value) for value in np.unique(field_ids[fold_test_mask]).tolist()
        )
        fold_predictions, fold_elapsed = _load_or_run_fold(
            run_id=run_id,
            run_fingerprint=run_fingerprint,
            checkpoint_dir=checkpoint_dir,
            progress_path=progress_path,
            features_path=feature_cache_path,
            labels_path=label_cache_path,
            field_ids_path=field_cache_path,
            test_fields=fold_test_fields,
            expected_test_indices=np.flatnonzero(fold_test_mask),
            fold_index=fold_index,
            seed=seed,
            n_estimators=n_estimators,
            n_jobs=n_jobs,
            timeout_seconds=fold_timeout_seconds,
            checkpoint_name=f"fold-{fold_index:02d}",
            resume=resume,
        )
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
            "elapsed_seconds": round(fold_elapsed, 3),
            "field_adjacency": field_adjacency_report(
                field_centroids,
                sorted(int(value) for value in np.unique(field_ids[fold_train_mask]).tolist()),
                sorted(int(value) for value in np.unique(field_ids[fold_test_mask]).tolist()),
            ),
        })
        state["completed_folds"] = sorted(set(state.get("completed_folds", [])) | {fold_index})
        state["status"] = "CROSS_VALIDATION_IN_PROGRESS"
        atomic_write_json(state_path, state)
        log_progress(
            progress_path,
            run_id,
            "fold_metrics_completed",
            fold=fold_index,
            elapsed_seconds=round(fold_elapsed, 3),
            macro_f1_present=fold_macro_variants["present_classes"]["macro_f1"],
            macro_f1_all_13_classes=fold_macro_variants["all_13_classes"]["macro_f1"],
            per_class_support={
                str(item["class_id"]): item["support"]
                for item in fold_metrics["class_metrics"]
            },
        )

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
            **config,
            "fold_timeout_seconds": fold_timeout_seconds,
            "band_selection": ["B02", "B03", "B04", "B05", "B06", "B07", "B08", "B8A", "B11", "B12"],
            "missing_value_mask": "label/field zero excluded; all selected bands finite and non-zero",
        },
        "run_fingerprint": run_fingerprint,
        "runner_sha256": runner_sha256,
        "profiling": {
            "tile_discovery_seconds": round(discovery_seconds, 3),
            "pixel_sampling_seconds": round(sample_seconds, 3),
            "holdout_fit_predict_seconds": round(holdout_seconds, 3),
            "cv_fold_seconds": {
                str(fold["fold"]): fold["elapsed_seconds"] for fold in fold_results
            },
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
    atomic_write_json(report_path, report)
    state["status"] = "COMPLETED"
    state["report_path"] = str(report_path)
    state["completed_at"] = completed_at.isoformat()
    state["evaluation_duration_ms"] = round(duration_ms, 3)
    atomic_write_json(state_path, state)
    log_progress(
        progress_path,
        run_id,
        "run_completed",
        report_path=str(report_path),
        evaluation_duration_ms=round(duration_ms, 3),
        cv_fold_seconds={
            str(fold["fold"]): fold["elapsed_seconds"] for fold in fold_results
        },
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a real but separate AgriFieldNet spectral baseline.")
    parser.add_argument("dataset_root", nargs="?", type=Path)
    parser.add_argument("--config", type=Path, help="JSON benchmark configuration")
    parser.add_argument("--fold-worker", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--max-pixels-per-tile", type=int)
    parser.add_argument("--max-pixels-per-field", type=int)
    parser.add_argument("--n-estimators", type=int)
    parser.add_argument("--n-jobs", type=int)
    parser.add_argument("--max-tiles", type=int)
    parser.add_argument("--n-splits", type=int)
    parser.add_argument("--fold-timeout-seconds", type=int)
    parser.add_argument("--progress-log", type=Path)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if args.fold_worker:
        run_fold_worker(args.fold_worker.resolve())
        return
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
    max_pixels_per_field = (
        args.max_pixels_per_field
        if args.max_pixels_per_field is not None
        else config.get("max_pixels_per_field", 100)
    )
    n_estimators = args.n_estimators if args.n_estimators is not None else int(config.get("n_estimators", 100))
    n_jobs = args.n_jobs if args.n_jobs is not None else int(config.get("n_jobs", -1))
    max_tiles = args.max_tiles if args.max_tiles is not None else config.get("max_tiles")
    n_splits = args.n_splits if args.n_splits is not None else int(config.get("n_splits", 5))
    fold_timeout_seconds = (
        args.fold_timeout_seconds
        if args.fold_timeout_seconds is not None
        else int(config.get("fold_timeout_seconds", 1800))
    )
    progress_log = args.progress_log or (
        Path(config["progress_log"]) if config.get("progress_log") else None
    )
    resume = args.resume or bool(config.get("resume", False))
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
        max_pixels_per_field=(
            int(max_pixels_per_field) if max_pixels_per_field is not None else None
        ),
        n_estimators=n_estimators,
        n_jobs=n_jobs,
        max_tiles=int(max_tiles) if max_tiles is not None else None,
        n_splits=n_splits,
        fold_timeout_seconds=fold_timeout_seconds,
        resume=resume,
        progress_log=progress_log,
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
