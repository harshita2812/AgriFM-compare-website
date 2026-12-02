"""Frozen-encoder linear-probe comparison on the AgriFieldNet 13-class benchmark.

Scope: AgriFieldNet Competition v1.0 (CC-BY-4.0), 13 source classes, pixel classification with
grouped field-ID 5-fold cross-validation. This is NOT the six-class, five-region study.

Protocol (identical for every feature set):
* the same seeded sampler as ``run_agrifieldnet_baseline.sample_pixels``;
* the same ``field_kfold`` grouped field-ID folds (seed 42);
* the same metrics (overall accuracy, present-class and all-13 macro F1, weighted F1, mIoU) and
  the same field-ID cluster bootstrap (1,000 resamples, 95% interval) over out-of-fold predictions;
* the same linear head for every feature set: StandardScaler + multinomial LogisticRegression
  (C=1.0, lbfgs), fitted on training folds only. C is fixed, not tuned, so no test fold informs it.

Feature sets: ``spectral`` (10 raw bands, linear head — controls for the head), ``resnet50``
(frozen ImageNet ResNet-50 layer3), ``prithvi`` (frozen Prithvi-EO-2.0-300M encoder). Encoder
features are read at each sampled pixel's nearest feature cell. Models that cannot be loaded are
written as BLOCKED reports with the exact error; nothing is substituted.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import sys
import time
import traceback
import uuid
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml.evaluation import multiclass_segmentation_metrics
from ml.pipeline.acquire_agrifieldnet import EXPECTED_CLASSES
from ml.pipeline.run_agrifieldnet_baseline import (
    ALL_CLASS_IDS,
    add_baseline_macro_f1_metrics,
    atomic_write_json,
    discover_training_tiles,
    field_bootstrap_metrics,
    field_kfold,
    git_revision,
    macro_f1_variants,
    sample_pixels,
    sha256,
)

SPECTRAL_BANDS = ("B02", "B03", "B04", "B05", "B06", "B07", "B08", "B8A", "B11", "B12")
EVALUATION_STATUS = "FROZEN_ENCODER_LINEAR_PROBE"
SCOPE = (
    "AgriFieldNet 13-class pixel benchmark, grouped field-ID 5-fold CV, frozen encoder + linear head. "
    "Not the six-class, five-region study; not spatial generalisation."
)
SUMMARY_KEYS = ("overall_accuracy", "macro_f1_present", "macro_f1_all_13_classes", "weighted_f1", "mIoU")


def _versions() -> dict[str, str]:
    result = {}
    for package in ("numpy", "scikit-learn", "rasterio", "torch", "torchvision", "safetensors"):
        try:
            result[package] = version(package)
        except PackageNotFoundError:
            result[package] = "unavailable"
    return result


def _hardware() -> dict[str, Any]:
    info: dict[str, Any] = {"platform": platform.platform(), "processor": platform.processor(), "cpu_count": os.cpu_count()}
    try:
        import torch

        info["torch_threads"] = torch.get_num_threads()
        info["device"] = "cpu"
    except ImportError:
        pass
    return info


def sample_hash(labels: np.ndarray, field_ids: np.ndarray, tile_ids: np.ndarray, rows: np.ndarray, cols: np.ndarray) -> str:
    digest = hashlib.sha256()
    for array in (labels.astype(np.int64), field_ids.astype(np.int64), rows.astype(np.int64), cols.astype(np.int64)):
        digest.update(np.ascontiguousarray(array).tobytes())
    digest.update("\n".join(tile_ids.tolist()).encode("utf-8"))
    return digest.hexdigest()


def compare_with_reference(reference_path: Path | None, labels: np.ndarray, field_ids: np.ndarray,
                           folds: list[tuple[np.ndarray, np.ndarray]]) -> dict[str, Any]:
    """Check that this run's sample and folds equal those of a completed RF report."""
    if reference_path is None:
        return {"reference_report": None, "matches": None, "checks": {}}
    reference = json.loads(reference_path.read_text(encoding="utf-8"))
    ref_folds = reference.get("cross_validation", {}).get("folds", [])
    checks = {
        "pixel_count": [int(reference.get("cross_validation_sample_count", -1)), int(len(labels))],
        "field_count": [int(reference.get("cross_validation_field_count", -1)), int(len(np.unique(field_ids)))],
        "fold_count": [len(ref_folds), len(folds)],
    }
    for index, (_, test_mask) in enumerate(folds):
        if index < len(ref_folds):
            checks[f"fold_{index}_test_pixels"] = [int(ref_folds[index].get("test_pixel_count", -1)), int(test_mask.sum())]
            checks[f"fold_{index}_test_fields"] = [
                sorted(ref_folds[index].get("test_fields", [])) == sorted(int(v) for v in np.unique(field_ids[test_mask])),
                True,
            ]
    matches = all(left == right for left, right in checks.values())
    return {
        "reference_report": str(reference_path),
        "reference_report_sha256": sha256(reference_path),
        "reference_run_id": reference.get("run_id"),
        "matches": matches,
        "checks": checks,
    }


def extract_features(tiles: list[dict[str, Any]], tile_ids: np.ndarray, rows: np.ndarray, cols: np.ndarray,
                     band_mean: np.ndarray, band_std: np.ndarray, model_names: list[str], asset_root: Path,
                     cache_dir: Path, log: Any) -> tuple[dict[str, np.ndarray], dict[str, dict[str, Any]]]:
    import rasterio
    import torch

    from ml.pipeline.frozen_encoders import ENCODERS, EncoderBlocked, finite_check, standardise

    torch.set_num_threads(os.cpu_count() or 4)
    spectral_index = {band: index for index, band in enumerate(SPECTRAL_BANDS)}
    outcomes: dict[str, dict[str, Any]] = {}
    features: dict[str, np.ndarray] = {}
    encoders = {}
    for name in model_names:
        cache = cache_dir / f"features_{name}.npy"
        meta_cache = cache_dir / f"features_{name}.json"
        if cache.is_file() and meta_cache.is_file():
            features[name] = np.load(cache, mmap_mode="r")
            outcomes[name] = json.loads(meta_cache.read_text(encoding="utf-8"))
            outcomes[name]["feature_cache_reused"] = True
            log("feature_cache_reused", model=name)
            continue
        started = time.perf_counter()
        try:
            encoders[name] = ENCODERS[name](asset_root)
            outcomes[name] = {"status": "LOADED", "load_seconds": round(time.perf_counter() - started, 3),
                              "checkpoint": encoders[name].checkpoint,
                              "preprocessing": encoders[name].preprocessing()}
            features[name] = np.zeros((len(tile_ids), encoders[name].feature_dim), dtype=np.float16)
            log("encoder_loaded", model=name, seconds=outcomes[name]["load_seconds"])
        except (EncoderBlocked, OSError, RuntimeError, ImportError) as error:
            outcomes[name] = {"status": "BLOCKED", "error": f"{type(error).__name__}: {error}",
                              "traceback": traceback.format_exc(limit=3)}
            log("encoder_blocked", model=name, error=str(error))
    if not encoders:
        return features, outcomes

    tiles_by_id = {tile["tile_id"]: tile for tile in tiles}
    order = np.argsort(tile_ids, kind="stable")
    sorted_tiles = tile_ids[order]
    starts = np.r_[0, np.flatnonzero(sorted_tiles[1:] != sorted_tiles[:-1]) + 1]
    ends = np.r_[starts[1:], len(order)]
    timing = {name: 0.0 for name in encoders}
    extraction_started = time.perf_counter()
    for count, (start, end) in enumerate(zip(starts, ends), start=1):
        tile = tiles_by_id[str(sorted_tiles[start])]
        indices = order[start:end]
        needed = sorted({band for encoder in encoders.values() for band in encoder.bands})
        arrays = {}
        for band in needed:
            with rasterio.open(tile["bands"][band]) as raster:
                arrays[band] = raster.read(1)
        height, width = arrays[needed[0]].shape
        for name, encoder in encoders.items():
            positions = [spectral_index[band] for band in encoder.bands]
            stack = np.stack([arrays[band] for band in encoder.bands])
            tensor = torch.from_numpy(standardise(stack, band_mean[positions], band_std[positions])).unsqueeze(0)
            tick = time.perf_counter()
            fmap = encoder(tensor)[0].numpy()  # D, gh, gw
            timing[name] += time.perf_counter() - tick
            cell_rows, cell_cols = encoder.pixel_cells(rows[indices], cols[indices], height, width)
            features[name][indices] = fmap[:, cell_rows, cell_cols].T.astype(np.float16)
        if count % 50 == 0 or count == len(starts):
            log("feature_progress", tiles_done=count, tiles_total=len(starts),
                elapsed_seconds=round(time.perf_counter() - extraction_started, 1))
    for name, encoder in encoders.items():
        finite_check(np.asarray(features[name], dtype=np.float32), name)
        outcomes[name]["status"] = "FEATURES_EXTRACTED"
        outcomes[name]["inference_seconds_total"] = round(timing[name], 3)
        outcomes[name]["inference_ms_per_tile"] = round(1000 * timing[name] / len(starts), 2)
        outcomes[name]["tiles_encoded"] = int(len(starts))
        np.save(cache_dir / f"features_{name}.npy", features[name])
        (cache_dir / f"features_{name}.json").write_text(json.dumps(outcomes[name], indent=2), encoding="utf-8")
    del encoders
    return features, outcomes


def probe_cross_validation(features: np.ndarray, labels: np.ndarray, field_ids: np.ndarray,
                           folds: list[tuple[np.ndarray, np.ndarray]], seed: int, max_iter: int,
                           log: Any, name: str) -> tuple[dict[str, Any], np.ndarray]:
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler

    class_names = [EXPECTED_CLASSES[value] for value in ALL_CLASS_IDS]
    oof = np.full(labels.shape, -1, dtype=np.int64)
    fold_results = []
    for fold_index, (train_mask, test_mask) in enumerate(folds):
        started = time.perf_counter()
        scaler = StandardScaler().fit(np.asarray(features[train_mask], dtype=np.float32))
        x_train = scaler.transform(np.asarray(features[train_mask], dtype=np.float32))
        head = LogisticRegression(C=1.0, max_iter=max_iter, random_state=seed)
        head.fit(x_train, labels[train_mask])
        del x_train
        predictions = head.predict(scaler.transform(np.asarray(features[test_mask], dtype=np.float32)))
        oof[test_mask] = predictions
        metrics = multiclass_segmentation_metrics(predictions, labels[test_mask], ALL_CLASS_IDS, class_names)
        variants = macro_f1_variants(predictions, labels[test_mask])
        add_baseline_macro_f1_metrics(metrics, variants)
        fold_results.append({
            "fold": fold_index,
            "train_field_count": int(len(np.unique(field_ids[train_mask]))),
            "test_field_count": int(len(np.unique(field_ids[test_mask]))),
            "train_pixel_count": int(train_mask.sum()),
            "test_pixel_count": int(test_mask.sum()),
            "per_class_support_all_13": {str(item["class_id"]): item["support"] for item in metrics["class_metrics"]},
            "overall_accuracy": metrics["overall_accuracy"],
            "macro_f1_present": variants["present_classes"]["macro_f1"],
            "macro_f1_all_13_classes": variants["all_13_classes"]["macro_f1"],
            "weighted_f1": metrics["weighted_f1"],
            "mIoU": metrics["mIoU"],
            "head_iterations": int(np.max(head.n_iter_)),
            "head_converged": bool(np.max(head.n_iter_) < max_iter),
            "elapsed_seconds": round(time.perf_counter() - started, 3),
        })
        log("probe_fold_completed", model=name, fold=fold_index, accuracy=metrics["overall_accuracy"],
            seconds=fold_results[-1]["elapsed_seconds"])
    if (oof < 0).any():
        raise RuntimeError("Out-of-fold predictions are incomplete.")

    def mean_std(key: str) -> dict[str, float]:
        values = np.asarray([item[key] for item in fold_results], dtype=np.float64)
        return {"mean": float(values.mean()), "std": float(values.std(ddof=1))}

    bootstrap = field_bootstrap_metrics(oof, labels, field_ids, ALL_CLASS_IDS, class_names, n_resamples=1000, seed=seed)
    return {
        "method": f"grouped_{len(folds)}_fold_field_id",
        "n_splits": len(folds),
        "seed": seed,
        "folds": fold_results,
        "summary": {key: mean_std(key) for key in SUMMARY_KEYS},
        "field_bootstrap": bootstrap,
        "status": "CROSS_VALIDATED_FIELD_LEVEL",
        "scope": "field-level cross-validation; not spatial generalization",
    }, oof


MODEL_LABELS = {
    "spectral": ("spectral-linear", "Spectral bands (10) + linear head", "Raw-band control for the linear head; no encoder."),
    "resnet50": ("resnet50-a1-in1k", "ResNet-50 ImageNet (frozen) + linear head", "Conventional supervised ImageNet backbone; not a geospatial foundation model."),
    "prithvi": ("prithvi-300m", "Prithvi-EO-2.0-300M (frozen) + linear head", "Geospatial foundation model encoder, frozen; single time step."),
}


def run_comparison(dataset_root: Path, asset_root: Path, output_dir: Path, models: list[str], seed: int = 42,
                   max_pixels_per_tile: int = 100, max_pixels_per_field: int | None = 25, n_splits: int = 5,
                   max_tiles: int | None = None, reference_report: Path | None = None, max_iter: int = 300) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    run_id = str(uuid.uuid4())
    progress_path = output_dir / "progress.jsonl"
    started_at = datetime.now(timezone.utc).isoformat()
    total_started = time.perf_counter()
    stages: dict[str, float] = {}

    def log(event: str, **details: Any) -> None:
        entry = {"time": datetime.now(timezone.utc).isoformat(), "run_id": run_id, "event": event, **details}
        with progress_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(entry) + "\n")
        print(json.dumps(entry), flush=True)

    log("run_started", models=models, max_tiles=max_tiles)
    tick = time.perf_counter()
    tiles = discover_training_tiles(dataset_root, max_tiles=max_tiles)
    stages["tile_discovery_seconds"] = round(time.perf_counter() - tick, 3)

    sample_cache = output_dir / "sample.npz"
    tick = time.perf_counter()
    if sample_cache.is_file():
        cached = np.load(sample_cache)
        spectral, labels, field_ids = cached["spectral"], cached["labels"], cached["field_ids"]
        tile_ids, rows, cols = cached["tile_ids"].astype(str), cached["rows"], cached["cols"]
        log("sample_cache_reused", pixels=int(len(labels)))
    else:
        sink: dict[str, np.ndarray] = {}
        spectral, labels, field_ids, tile_ids, _, _ = sample_pixels(
            dataset_root, tiles, max_pixels=max_pixels_per_tile, seed=seed,
            max_pixels_per_field=max_pixels_per_field, location_sink=sink,
        )
        rows, cols = sink["rows"], sink["cols"]
        np.savez(sample_cache, spectral=spectral, labels=labels, field_ids=field_ids, tile_ids=tile_ids, rows=rows, cols=cols)
    stages["pixel_sampling_seconds"] = round(time.perf_counter() - tick, 3)
    log("sampling_completed", pixels=int(len(labels)), fields=int(len(np.unique(field_ids))))

    folds = field_kfold(field_ids, n_splits=n_splits, seed=seed)
    identity = compare_with_reference(reference_report, labels, field_ids, folds)
    log("reference_identity_checked", matches=identity["matches"])

    band_mean = spectral.astype(np.float64).mean(axis=0)
    band_std = spectral.astype(np.float64).std(axis=0)
    normalisation = {
        "method": "label-free per-band z-score over all sampled pixels (all folds); identical for every model",
        "bands": list(SPECTRAL_BANDS),
        "mean": band_mean.round(6).tolist(),
        "std": band_std.round(6).tolist(),
        "limitation": "Statistics include test-fold pixels (no labels used). Fold-specific statistics would require re-encoding per fold.",
    }

    encoder_names = [name for name in models if name != "spectral"]
    tick = time.perf_counter()
    features, outcomes = extract_features(tiles, tile_ids, rows, cols, band_mean.astype(np.float32),
                                          band_std.astype(np.float32), encoder_names, asset_root, output_dir, log)
    stages["feature_extraction_seconds"] = round(time.perf_counter() - tick, 3)
    if "spectral" in models:
        features["spectral"] = spectral.astype(np.float32)
        outcomes["spectral"] = {"status": "FEATURES_EXTRACTED", "preprocessing": {"bands": list(SPECTRAL_BANDS)}}

    configuration = {
        "seed": seed, "n_splits": n_splits, "max_pixels_per_tile": max_pixels_per_tile,
        "max_pixels_per_field": max_pixels_per_field, "max_tiles": max_tiles,
        "sampling_method": "run_agrifieldnet_baseline.sample_pixels (seeded per-tile sample, class-stratified per-field cap)",
        "head": {"type": "StandardScaler + multinomial LogisticRegression", "C": 1.0, "solver": "lbfgs",
                 "max_iter": max_iter, "tuning": "none (fixed C; no test-fold information used)"},
        "feature_storage": "float16",
        "cpu_feasibility_note": "CPU-only, 5.9 GB RAM host: reduced sampling configuration chosen to bound feature memory.",
    }
    dataset_manifest = dataset_root / "import-manifest.json"
    common = {
        "run_id": run_id,
        "benchmark": "agrifieldnet-13-class-frozen-encoder-linear-probe",
        "evaluation_status": EVALUATION_STATUS,
        "scope": SCOPE,
        "dataset": "AgriFieldNet Competition v1.0",
        "dataset_license": "CC-BY-4.0",
        "dataset_root": str(dataset_root),
        "dataset_manifest_sha256": sha256(dataset_manifest) if dataset_manifest.is_file() else None,
        "training_tiles_used": len(tiles),
        "cross_validation_sample_count": int(len(labels)),
        "cross_validation_field_count": int(len(np.unique(field_ids))),
        "sample_sha256": sample_hash(labels, field_ids, tile_ids, rows, cols),
        "sample_identity_with_reference": identity,
        "input_normalisation": normalisation,
        "configuration": configuration,
        "git_revision": git_revision(),
        "code_sha256": {
            "run_frozen_probe_comparison.py": sha256(Path(__file__)),
            "frozen_encoders.py": sha256(Path(__file__).with_name("frozen_encoders.py")),
            "run_agrifieldnet_baseline.py": sha256(Path(__file__).with_name("run_agrifieldnet_baseline.py")),
        },
        "dependency_versions": _versions(),
        "hardware": _hardware(),
        "started_at": started_at,
    }

    summary_rows = []
    from ml.pipeline.frozen_encoders import BLOCKED_ENCODERS

    for name in models:
        model_id, display, note = MODEL_LABELS[name]
        report_path = output_dir / f"agrifieldnet_probe_{name}_report.json"
        outcome = outcomes.get(name, {"status": "BLOCKED", "error": "Model was not requested or not loaded."})
        report = {**common, "model": name, "model_id": model_id, "model_name": display, "model_note": note,
                  "encoder": outcome}
        if outcome.get("status") != "FEATURES_EXTRACTED":
            report.update({"evaluation_status": "BLOCKED", "blocked_reason": outcome.get("error")})
        else:
            tick = time.perf_counter()
            cross_validation, oof = probe_cross_validation(features[name], labels, field_ids, folds, seed, max_iter, log, name)
            predictions_path = output_dir / f"agrifieldnet_probe_{name}_oof_predictions.npz"
            np.savez_compressed(predictions_path, predictions=oof, labels=labels, field_ids=field_ids)
            report.update({
                "cross_validation": cross_validation,
                "probe_seconds": round(time.perf_counter() - tick, 3),
                "cross_validation_predictions": str(predictions_path),
                "cross_validation_predictions_sha256": sha256(predictions_path),
            })
        report["completed_at"] = datetime.now(timezone.utc).isoformat()
        report["stage_seconds"] = stages
        atomic_write_json(report_path, report)
        summary_rows.append({"model": name, "status": report["evaluation_status"], "report": str(report_path)})
        log("report_written", model=name, status=report["evaluation_status"], report=str(report_path))

    for name, blocked in BLOCKED_ENCODERS.items():
        report_path = output_dir / f"agrifieldnet_probe_{name}_report.json"
        atomic_write_json(report_path, {**common, "model": name, "model_id": blocked["model_id"],
                                        "model_name": blocked["display_name"], "evaluation_status": "BLOCKED",
                                        "blocked_reason": blocked["error"], "completed_at": datetime.now(timezone.utc).isoformat()})
        summary_rows.append({"model": name, "status": "BLOCKED", "report": str(report_path)})

    summary = {"run_id": run_id, "scope": SCOPE, "models": summary_rows,
               "total_seconds": round(time.perf_counter() - total_started, 3), "stage_seconds": stages}
    atomic_write_json(output_dir / "comparison_summary.json", summary)
    log("run_completed", total_seconds=summary["total_seconds"])
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument("--asset-root", type=Path, default=Path(os.environ.get("AGRIFM_ASSET_ROOT", ROOT)))
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--models", default="spectral,resnet50,prithvi")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--max-pixels-per-tile", type=int, default=100)
    parser.add_argument("--max-pixels-per-field", type=int, default=25)
    parser.add_argument("--n-splits", type=int, default=5)
    parser.add_argument("--max-tiles", type=int)
    parser.add_argument("--max-iter", type=int, default=300)
    parser.add_argument("--reference-report", type=Path)
    args = parser.parse_args()
    run_comparison(
        dataset_root=args.dataset_root.resolve(), asset_root=args.asset_root.resolve(), output_dir=args.output_dir.resolve(),
        models=[item.strip() for item in args.models.split(",") if item.strip()], seed=args.seed,
        max_pixels_per_tile=args.max_pixels_per_tile, max_pixels_per_field=args.max_pixels_per_field,
        n_splits=args.n_splits, max_tiles=args.max_tiles, reference_report=args.reference_report, max_iter=args.max_iter,
    )


if __name__ == "__main__":
    main()
