"""Tests for the frozen-encoder linear-probe comparison and its API surface."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin

import apps.api.main  # noqa: F401  -- routers import main; load it first to avoid a circular import
try:  # torch is an ML extra (requirements-ml.txt); encoder tests skip without it
    from ml.pipeline.frozen_encoders import BLOCKED_ENCODERS, EncoderBlocked, standardise, verify_checkpoint
    HAS_TORCH = True
except ImportError:
    HAS_TORCH = False
from ml.pipeline.run_agrifieldnet_baseline import field_kfold, sample_pixels
from ml.pipeline.run_frozen_probe_comparison import (
    SPECTRAL_BANDS,
    compare_with_reference,
    probe_cross_validation,
    sample_hash,
)

BANDS = ("B02", "B03", "B04", "B05", "B06", "B07", "B08", "B8A", "B11", "B12")


def _write(path: Path, array: np.ndarray) -> None:
    with rasterio.open(path, "w", driver="GTiff", height=array.shape[0], width=array.shape[1], count=1,
                       dtype=array.dtype, crs="EPSG:32644", transform=from_origin(500000, 3000000, 10, 10)) as dst:
        dst.write(array, 1)


def _synthetic_tile(directory: Path, tile_id: str, seed: int) -> dict:
    rng = np.random.default_rng(seed)
    size = 12
    labels = rng.choice([1, 2, 4], size=(size, size)).astype(np.uint8)
    labels[0, :] = 0  # unlabeled row must never be sampled
    fields = (np.arange(size * size).reshape(size, size) // 18 + 1 + seed * 100).astype(np.uint16)
    tile = {"tile_id": tile_id, "bands": {}, "labels": directory / f"{tile_id}_labels.tif",
            "field_ids": directory / f"{tile_id}_field_ids.tif"}
    _write(tile["labels"], labels)
    _write(tile["field_ids"], fields)
    for index, band in enumerate(BANDS):
        values = (rng.integers(1, 250, size=(size, size))).astype(np.uint8)
        path = directory / f"{tile_id}_{band}.tif"
        _write(path, values)
        tile["bands"][band] = path
    return tile


class SamplerLocationTests(unittest.TestCase):
    def test_location_sink_aligns_with_sampled_spectra_and_does_not_change_sampling(self):
        with tempfile.TemporaryDirectory() as temp:
            tiles = [_synthetic_tile(Path(temp), "aaaaa", 1), _synthetic_tile(Path(temp), "bbbbb", 2)]
            plain = sample_pixels(Path(temp), tiles, max_pixels=40, seed=42, max_pixels_per_field=5)
            sink: dict = {}
            located = sample_pixels(Path(temp), tiles, max_pixels=40, seed=42, max_pixels_per_field=5, location_sink=sink)
            for left, right in zip(plain[:4], located[:4]):
                np.testing.assert_array_equal(left, right)
            spectra, labels, _, tile_ids = located[:4]
            self.assertEqual(len(sink["rows"]), len(labels))
            rasters = {}
            for tile in tiles:
                with rasterio.open(tile["labels"]) as src:
                    label_array = src.read(1)
                stack = []
                for band in BANDS:
                    with rasterio.open(tile["bands"][band]) as src:
                        stack.append(src.read(1))
                rasters[tile["tile_id"]] = (label_array, np.stack(stack, axis=-1))
            for index in range(len(labels)):
                label_array, stack = rasters[str(tile_ids[index])]
                row, col = int(sink["rows"][index]), int(sink["cols"][index])
                self.assertNotEqual(row, 0)
                self.assertEqual(label_array[row, col], labels[index])
                np.testing.assert_array_equal(stack[row, col].astype(np.float32), spectra[index])


class ProbeProtocolTests(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(0)
        self.field_ids = np.repeat(np.arange(1, 41), 10)
        field_class = rng.choice([1, 2, 4], size=40)
        self.labels = field_class[self.field_ids - 1]
        centres = {1: 0.0, 2: 3.0, 4: -3.0}
        self.features = np.stack([np.array([centres[label], -centres[label]]) for label in self.labels]) + rng.normal(0, 0.5, (400, 2))
        self.folds = field_kfold(self.field_ids, n_splits=5, seed=42)

    def test_folds_never_share_field_ids(self):
        for train_mask, test_mask in self.folds:
            self.assertFalse(set(self.field_ids[train_mask]) & set(self.field_ids[test_mask]))

    def test_probe_reports_fold_mean_std_and_field_bootstrap_ci(self):
        result, oof = probe_cross_validation(self.features.astype(np.float16), self.labels, self.field_ids,
                                             self.folds, seed=42, max_iter=200, log=lambda *a, **k: None, name="t")
        self.assertTrue((oof >= 0).all())
        self.assertEqual(len(result["folds"]), 5)
        accuracy = result["summary"]["overall_accuracy"]
        self.assertGreater(accuracy["mean"], 0.9)  # separable synthetic classes
        interval = result["field_bootstrap"]["confidence_intervals"]["overall_accuracy"]
        self.assertLessEqual(interval["lower"], interval["upper"])
        self.assertEqual(result["field_bootstrap"]["resampling_unit"], "field_id")
        self.assertEqual(sum(fold["test_pixel_count"] for fold in result["folds"]), len(self.labels))

    def test_reference_identity_detects_matching_and_different_samples(self):
        folds = [{"test_pixel_count": int(test.sum()), "test_fields": sorted(int(v) for v in np.unique(self.field_ids[test]))}
                 for _, test in self.folds]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "rf.json"
            path.write_text(json.dumps({"run_id": "r", "cross_validation_sample_count": 400, "cross_validation_field_count": 40,
                                        "cross_validation": {"folds": folds}}), encoding="utf-8")
            self.assertTrue(compare_with_reference(path, self.labels, self.field_ids, self.folds)["matches"])
            other = field_kfold(self.field_ids, n_splits=5, seed=7)
            self.assertFalse(compare_with_reference(path, self.labels, self.field_ids, other)["matches"])
        self.assertIsNone(compare_with_reference(None, self.labels, self.field_ids, self.folds)["matches"])

    def test_sample_hash_changes_when_a_pixel_location_changes(self):
        rows = np.arange(400) % 12
        cols = np.arange(400) % 7
        tiles = np.asarray(["aaaaa"] * 400)
        base = sample_hash(self.labels, self.field_ids, tiles, rows, cols)
        moved = cols.copy()
        moved[3] += 1
        self.assertNotEqual(base, sample_hash(self.labels, self.field_ids, tiles, rows, moved))


@unittest.skipUnless(HAS_TORCH, "torch not installed (pip install -r requirements-ml.txt)")
class EncoderSafetyTests(unittest.TestCase):
    def test_missing_checkpoint_blocks_instead_of_using_random_weights(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(EncoderBlocked):
                verify_checkpoint(Path(temp), "resnet50-a1-in1k")

    def test_checkpoint_hash_mismatch_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "models" / "resnet50-a1-in1k.safetensors"
            target.parent.mkdir()
            target.write_bytes(b"not the pinned checkpoint")
            with self.assertRaisesRegex(EncoderBlocked, "SHA-256 mismatch"):
                verify_checkpoint(Path(temp), "resnet50-a1-in1k")

    def test_unrun_models_are_declared_blocked_with_reasons(self):
        self.assertEqual(set(BLOCKED_ENCODERS), {"satmae", "croma"})
        for entry in BLOCKED_ENCODERS.values():
            self.assertEqual(entry["status"], "BLOCKED")
            self.assertTrue(entry["error"].startswith("Not run"))

    def test_standardise_is_per_band_z_score(self):
        stack = np.stack([np.full((4, 4), 10.0), np.full((4, 4), 30.0)])
        out = standardise(stack, np.array([10.0, 20.0], dtype=np.float32), np.array([2.0, 5.0], dtype=np.float32))
        np.testing.assert_allclose(out[0], 0.0)
        np.testing.assert_allclose(out[1], 2.0)
        self.assertEqual(len(SPECTRAL_BANDS), 10)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ComparisonEndpointTests(unittest.TestCase):
    """Exercises the report-reading logic behind GET /api/evaluations/comparison."""

    def _summary(self, value: float) -> dict:
        keys = ("overall_accuracy", "macro_f1_present", "macro_f1_all_13_classes", "weighted_f1", "mIoU")
        return {
            "summary": {key: {"mean": value, "std": 0.01} for key in keys},
            "field_bootstrap": {"confidence_intervals": {key: {"lower": value - 0.02, "upper": value + 0.02} for key in keys}},
            "folds": [],
        }

    def _write_report(self, directory: Path, name: str, report: dict, predictions: bool = True) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        if predictions:
            npz = directory / f"{name}.npz"
            np.savez(npz, predictions=np.arange(5))
            report["cross_validation_predictions"] = str(npz)
            report["cross_validation_predictions_sha256"] = _sha(npz)
        path = directory / name
        path.write_text(json.dumps(report), encoding="utf-8")
        return path

    def _fixture(self, root: Path) -> None:
        common = {"git_revision": "abc", "dataset_manifest_sha256": "d" * 64, "cross_validation_sample_count": 400,
                  "cross_validation_field_count": 40}
        rf = self._write_report(root / "evaluations" / "rf", "agrifieldnet_spectral_rf_report.json",
                                {**common, "run_id": "rf-run", "evaluation_status": "CROSS_VALIDATED_BASELINE",
                                 "cross_validation": self._summary(0.5)})
        probe_dir = root / "evaluations" / "probe"
        identity = {"matches": True, "reference_report": str(rf)}
        for model, value in (("spectral", 0.4), ("resnet50", 0.45), ("prithvi", 0.55)):
            self._write_report(probe_dir, f"agrifieldnet_probe_{model}_report.json",
                               {**common, "run_id": "probe-run", "model": model, "model_name": model,
                                "evaluation_status": "FROZEN_ENCODER_LINEAR_PROBE", "configuration": {"max_tiles": None},
                                "completed_at": "2026-12-02T00:00:00", "sample_identity_with_reference": identity,
                                "cross_validation": self._summary(value)})
        self._write_report(probe_dir, "agrifieldnet_probe_satmae_report.json",
                           {**common, "run_id": "probe-run", "model": "satmae", "model_name": "SatMAE",
                            "evaluation_status": "BLOCKED", "blocked_reason": "Not run: test",
                            "configuration": {"max_tiles": None}, "completed_at": "2026-12-02T00:00:00"}, predictions=False)
        self._write_report(root / "evaluations" / "smoke", "agrifieldnet_probe_prithvi_report.json",
                           {**common, "run_id": "smoke-run", "model": "prithvi", "evaluation_status": "FROZEN_ENCODER_LINEAR_PROBE",
                            "configuration": {"max_tiles": 3}, "completed_at": "2026-12-03T00:00:00",
                            "cross_validation": self._summary(0.9)})

    def test_rows_are_read_from_reports_with_verified_provenance_and_blocked_rows(self):
        from apps.api.routers.evaluations import build_comparison

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._fixture(root)
            result = build_comparison(root)
            self.assertEqual(result["status"], "AVAILABLE")
            self.assertIn("NOT the six-class", result["scope"])
            self.assertEqual([row["model"] for row in result["rows"]], ["random_forest", "spectral", "resnet50", "prithvi", "satmae"])
            self.assertNotIn("smoke-run", {row["run_id"] for row in result["rows"]})
            prithvi = next(row for row in result["rows"] if row["model"] == "prithvi")
            self.assertEqual(prithvi["metrics"]["overall_accuracy"]["mean"], 0.55)
            self.assertAlmostEqual(prithvi["metrics"]["overall_accuracy"]["ci_upper"], 0.57)
            self.assertEqual(prithvi["provenance_status"], "verified")
            satmae = next(row for row in result["rows"] if row["model"] == "satmae")
            self.assertEqual(satmae["status"], "BLOCKED")
            self.assertIsNone(satmae["metrics"])

    def test_tampered_prediction_artifact_is_unverified(self):
        from apps.api.routers.evaluations import build_comparison

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._fixture(root)
            (root / "evaluations" / "probe" / "agrifieldnet_probe_resnet50_report.json.npz").write_bytes(b"tampered")
            resnet = next(row for row in build_comparison(root)["rows"] if row["model"] == "resnet50")
            self.assertEqual(resnet["provenance_status"], "unverified")
            self.assertTrue(resnet["provenance_problems"])

    def test_missing_asset_root_is_reported_not_raised(self):
        from apps.api.routers.evaluations import build_comparison

        result = build_comparison(Path(tempfile.gettempdir()) / "agrifm-no-such-asset-root")
        self.assertEqual(result["status"], "ASSETS_UNAVAILABLE")
        self.assertEqual(result["rows"], [])

    def test_methodology_lists_eight_owner_decisions_and_future_command(self):
        from apps.api.routers.catalog import get_methodology

        methodology = get_methodology()
        self.assertEqual(len(methodology["owner_decisions"]), 8)
        self.assertTrue(all(item["recommended_default"] for item in methodology["owner_decisions"]))
        self.assertIn("research_evaluation", methodology["future_command"])
        self.assertEqual(methodology["future_work_status"], "BLOCKED_ON_OWNER_DECISIONS")

    def test_endpoint_is_routed(self):
        # No TestClient: newer Starlette needs an extra client package that is not a project dependency.
        # The live HTTP route is exercised by the Playwright suite.
        from apps.api.routers.evaluations import get_benchmark_comparison, router

        routes = {route.path: route for route in router.routes if hasattr(route, "methods")}
        self.assertIn("GET", routes["/api/evaluations/comparison"].methods)
        previous = os.environ.get("AGRIFM_ASSET_ROOT")
        os.environ["AGRIFM_ASSET_ROOT"] = str(Path(tempfile.gettempdir()) / "agrifm-no-such-asset-root")
        try:
            # Without the asset root the endpoint falls back to committed report snapshots (provenance is verified only if the prediction artifacts exist).
            result = get_benchmark_comparison()
            self.assertIn(result["status"], {"AVAILABLE", "ASSETS_UNAVAILABLE"})
            self.assertEqual(result["source"], "committed_snapshot")
        finally:
            if previous is None:
                os.environ.pop("AGRIFM_ASSET_ROOT", None)
            else:
                os.environ["AGRIFM_ASSET_ROOT"] = previous


if __name__ == "__main__":
    unittest.main()
