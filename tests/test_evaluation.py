import hashlib
import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
import rasterio

from ml.evaluation import (
    block_bootstrap_confidence_intervals,
    multiclass_segmentation_metrics,
)
from ml.pipeline.splits import (
    build_leave_one_region_out_splits,
    split_sha256,
    write_split_file,
)
from ml.geospatial import validate_geojson, validate_spatial_assignments
from ml.adapters import AdapterUnavailable, get_adapter
from ml.pipeline.research_evaluation import preflight_research_evaluation


class MulticlassMetricTests(unittest.TestCase):
    def test_multiclass_metrics_include_per_class_scores_and_macro_averages(self):
        metrics = multiclass_segmentation_metrics(
            predictions=[0, 1, 2, 2],
            labels=[0, 1, 1, 2],
            class_ids=[0, 1, 2],
            class_names=["Other", "Wheat", "Rice"],
        )

        self.assertAlmostEqual(metrics["overall_accuracy"], 0.75)
        self.assertAlmostEqual(metrics["mIoU"], 2 / 3)
        self.assertAlmostEqual(metrics["macro_f1"], 7 / 9)
        self.assertAlmostEqual(metrics["weighted_f1"], 3 / 4)
        self.assertEqual(
            [item["class_name"] for item in metrics["class_metrics"]],
            ["Other", "Wheat", "Rice"],
        )
        self.assertAlmostEqual(metrics["class_metrics"][1]["iou"], 0.5)

    def test_multiclass_metrics_reject_values_outside_the_label_schema(self):
        with self.assertRaisesRegex(ValueError, "not a declared class ID"):
            multiclass_segmentation_metrics(
                predictions=[0, 3],
                labels=[0, 1],
                class_ids=[0, 1, 2],
            )

    def test_block_bootstrap_is_reproducible_and_reports_all_resamples(self):
        blocks = {
            "block-a": ([0, 1, 2], [0, 1, 2]),
            "block-b": ([0, 2, 2], [0, 1, 2]),
        }
        first = block_bootstrap_confidence_intervals(
            blocks,
            class_ids=[0, 1, 2],
            class_names=["Other", "Wheat", "Rice"],
            n_resamples=1000,
            seed=42,
        )
        second = block_bootstrap_confidence_intervals(
            blocks,
            class_ids=[0, 1, 2],
            class_names=["Other", "Wheat", "Rice"],
            n_resamples=1000,
            seed=42,
        )

        self.assertEqual(first, second)
        self.assertEqual(first["confidence_intervals"]["mIoU"]["valid_resamples"], 1000)
        self.assertEqual(first["seed"], 42)


class GeographicSplitTests(unittest.TestCase):
    REGIONS = ["punjab", "up", "maharashtra", "karnataka", "bihar"]

    def make_samples(self):
        return [
            {
                "sample_id": f"{region}-{block}-{tile}",
                "region_id": region,
                "spatial_block_id": block,
            }
            for region in self.REGIONS
            for block in ("block-a", "block-b", "block-c")
            for tile in (1, 2)
        ]

    def test_region_holdout_and_spatial_folds_have_no_group_leakage(self):
        samples = self.make_samples()
        split = build_leave_one_region_out_splits(
            samples,
            self.REGIONS,
            spatial_folds=3,
            seed=42,
        )
        by_id = {sample["sample_id"]: sample for sample in samples}

        self.assertEqual(len(split["outer_folds"]), len(self.REGIONS))
        for outer in split["outer_folds"]:
            self.assertFalse(set(outer["train_ids"]) & set(outer["test_ids"]))
            self.assertEqual(
                {by_id[sample_id]["region_id"] for sample_id in outer["test_ids"]},
                {outer["held_out_region"]},
            )
            self.assertNotIn(
                outer["held_out_region"],
                {by_id[sample_id]["region_id"] for sample_id in outer["train_ids"]},
            )
            for fold in outer["spatial_cv"]:
                train_groups = {
                    (by_id[sample_id]["region_id"], by_id[sample_id]["spatial_block_id"])
                    for sample_id in fold["train_ids"]
                }
                validation_groups = {
                    (by_id[sample_id]["region_id"], by_id[sample_id]["spatial_block_id"])
                    for sample_id in fold["validation_ids"]
                }
                self.assertFalse(train_groups & validation_groups)

    def test_split_hash_and_saved_file_are_deterministic(self):
        split = build_leave_one_region_out_splits(
            self.make_samples(),
            self.REGIONS,
            spatial_folds=3,
            seed=42,
        )
        self.assertEqual(
            split_sha256(split),
            split_sha256(build_leave_one_region_out_splits(
                self.make_samples(),
                self.REGIONS,
                spatial_folds=3,
                seed=42,
            )),
        )

        with self.subTest("file hash matches saved bytes"):
            with tempfile.TemporaryDirectory(prefix="agrifm-split-test-") as directory:
                path = Path(directory) / "split.json"
                digest = write_split_file(path, split)
                self.assertEqual(digest, hashlib.sha256(path.read_bytes()).hexdigest())

    def test_split_requires_spatial_block_ids(self):
        sample = {"sample_id": "tile-1", "region_id": "punjab"}
        with self.assertRaisesRegex(ValueError, "spatial_block_id"):
            build_leave_one_region_out_splits(
                [sample],
                self.REGIONS,
                spatial_folds=2,
            )


class AOIAndLeakageValidationTests(unittest.TestCase):
    def test_geojson_polygon_reports_bounds_and_approximate_area(self):
        result = validate_geojson({
            "type": "Polygon",
            "coordinates": [[[75, 30], [76, 30], [76, 31], [75, 31], [75, 30]]],
        })
        self.assertEqual(result["bounds"], [75.0, 30.0, 76.0, 31.0])
        self.assertGreater(result["area_km2"], 1000)
        self.assertIn("approximation", result["area_method"])

    def test_invalid_and_unclosed_geojson_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "closed"):
            validate_geojson({"type": "Polygon", "coordinates": [[[75, 30], [76, 30], [76, 31], [75, 31]]]})
        with self.assertRaisesRegex(ValueError, "WGS84"):
            validate_geojson({"type": "Polygon", "coordinates": [[[200, 30], [201, 30], [201, 31], [200, 31], [200, 30]]]})
        with self.assertRaisesRegex(ValueError, "self-intersects"):
            validate_geojson({"type": "Polygon", "coordinates": [[[0, 0], [2, 2], [0, 2], [2, 0], [0, 0]]]})

    def test_spatial_block_leakage_is_reported(self):
        report = validate_spatial_assignments([
            {"sample_id": "a", "spatial_block_id": "block-1", "split": "train"},
            {"sample_id": "b", "spatial_block_id": "block-1", "split": "test"},
        ])
        self.assertFalse(report["valid"])
        self.assertEqual(report["leaked_spatial_blocks"], ["block-1"])

    def test_unimplemented_model_task_pair_fails_closed(self):
        with self.assertRaisesRegex(AdapterUnavailable, "No verified inference adapter"):
            get_adapter("resnet", "crop-segmentation")


class StudyConfigurationTests(unittest.TestCase):
    def test_primary_task_keeps_missing_aois_explicit(self):
        from ml.pipeline.study_config import APPROVED_PRIMARY_TASK, STUDY_REGIONS

        self.assertEqual(len(STUDY_REGIONS), 5)
        self.assertIn("Western Uttar Pradesh", [item["name"] for item in STUDY_REGIONS])
        self.assertEqual(
            APPROVED_PRIMARY_TASK["classes"],
            ["Wheat", "Rice", "Cotton", "Sugarcane", "Maize", "other"],
        )
        self.assertTrue(all(item["approved_aoi"] is None for item in STUDY_REGIONS))
        self.assertEqual(APPROVED_PRIMARY_TASK["status"], "blocked_missing_compatible_labels_and_approved_aois")

    def test_research_evaluation_preflight_fails_closed_without_manifest(self):
        with tempfile.TemporaryDirectory(prefix="agrifm-preflight-test-") as directory:
            report = preflight_research_evaluation(
                Path(directory) / "research-manifest.json"
            )

        self.assertEqual(report["status"], "BLOCKED")
        self.assertFalse(report["can_execute"])
        self.assertIn("manifest is missing", report["blockers"][0])

    def test_research_evaluation_preflight_checks_schema_aois_and_artifacts(self):
        with tempfile.TemporaryDirectory(prefix="agrifm-preflight-test-") as directory:
            directory_path = Path(directory)
            manifest_path = directory_path / "research-manifest.json"
            manifest_path.write_text(json.dumps({
                "task": "five-region-six-class-crop-segmentation",
                "classes": ["Wheat", "Rice", "Cotton", "Sugarcane", "Maize", "other"],
                "regions": ["punjab", "up", "maharashtra", "karnataka", "bihar"],
                "imagery_manifest": "imagery.json",
                "labels_manifest": "labels.json",
                "split_manifest": "split.json",
                "models": {},
                "metric_config": {"block_bootstrap": True},
                "aois": {},
            }), encoding="utf-8")
            report = preflight_research_evaluation(manifest_path)

        self.assertEqual(report["status"], "BLOCKED")
        self.assertFalse(report["can_execute"])
        self.assertTrue(any("Approved AOI" in item for item in report["blockers"]))
        self.assertTrue(any("model/checkpoint mapping" in item for item in report["blockers"]))
        self.assertTrue(any("Required imagery_manifest" in item for item in report["blockers"]))


class AgriFieldNetBaselineTests(unittest.TestCase):
    def test_weighted_f1_is_support_weighted_and_undefined_classes_are_handled(self):
        metrics = multiclass_segmentation_metrics(
            predictions=[1, 1, 2],
            labels=[1, 2, 2],
            class_ids=[1, 2, 3],
            class_names=["Wheat", "Rice", "Cotton"],
        )
        self.assertAlmostEqual(metrics["weighted_f1"], 2 / 3)
        absent = metrics["class_metrics"][2]
        self.assertEqual(absent["support"], 0)
        self.assertIsNone(absent["precision"])
        self.assertIsNone(absent["recall"])
        self.assertIsNone(absent["f1"])

    def test_baseline_discovers_aligned_label_field_and_band_files(self):
        from ml.pipeline.run_agrifieldnet_baseline import discover_training_tiles

        with tempfile.TemporaryDirectory(prefix="agrifm-baseline-test-") as directory:
            root = Path(directory)
            label_dir = root / "train_labels"
            source_dir = root / "source" / "tile-a"
            label_dir.mkdir()
            source_dir.mkdir(parents=True)
            profile = {
                "driver": "GTiff", "height": 2, "width": 2, "count": 1,
                "dtype": "uint16", "crs": "EPSG:32644",
                "transform": rasterio.transform.from_origin(100, 100, 10, 10),
            }
            label_path = label_dir / "ref_agrifieldnet_competition_v1_labels_train_001c1.tif"
            field_path = label_dir / "ref_agrifieldnet_competition_v1_labels_train_001c1_field_ids.tif"
            with rasterio.open(label_path, "w", **profile) as raster:
                raster.write(np.ones((1, 2, 2), dtype=np.uint16))
            with rasterio.open(field_path, "w", **profile) as raster:
                raster.write(np.ones((1, 2, 2), dtype=np.uint16))
            for band in ("B01", "B02", "B03", "B04", "B05", "B06",
                          "B07", "B08", "B09", "B11", "B12", "B8A"):
                band_path = source_dir / f"ref_agrifieldnet_competition_v1_001c1_{band}_10m.tif"
                with rasterio.open(band_path, "w", **profile) as raster:
                    raster.write(np.ones((1, 2, 2), dtype=np.uint16))

            tiles = discover_training_tiles(root)
            self.assertEqual(len(tiles), 1)
            self.assertEqual(tiles[0]["tile_id"], "001c1")
            self.assertEqual(set(tiles[0]["bands"]), {
                "B01", "B02", "B03", "B04", "B05", "B06",
                "B07", "B08", "B09", "B11", "B12", "B8A",
            })

    def test_grouped_field_kfold_has_no_overlap_and_is_deterministic(self):
        from ml.pipeline.run_agrifieldnet_baseline import field_kfold

        fields = np.arange(1, 21)
        pixels = np.repeat(fields, 3)
        first = field_kfold(pixels, n_splits=5, seed=42)
        second = field_kfold(pixels, n_splits=5, seed=42)
        self.assertEqual(len(first), 5)
        for fold_index, (train_mask, test_mask) in enumerate(first):
            self.assertFalse(np.isin(pixels[train_mask], pixels[test_mask]).any())
            self.assertTrue(train_mask.any())
            self.assertTrue(test_mask.any())
            self.assertTrue(np.array_equal(train_mask, second[fold_index][0]))
            self.assertTrue(np.array_equal(test_mask, second[fold_index][1]))

    def test_per_field_sampling_is_capped_and_seeded(self):
        from ml.pipeline.run_agrifieldnet_baseline import field_stratified_sample_indices

        fields = np.asarray([1] * 8 + [2] * 3 + [3] * 6)
        labels = np.asarray([0] * 6 + [1] * 2 + [0] * 2 + [1] + [0] * 3 + [1] * 3)
        first = field_stratified_sample_indices(fields, max_pixels_per_field=4, seed=19, labels=labels)
        second = field_stratified_sample_indices(fields, max_pixels_per_field=4, seed=19, labels=labels)
        self.assertTrue(np.array_equal(first, second))
        self.assertTrue(np.all(np.unique(fields[first], return_counts=True)[1] <= 4))
        self.assertEqual(set(fields[first]), {1, 2, 3})
        for field in np.unique(fields):
            self.assertEqual(set(labels[first][fields[first] == field]), {0, 1})

    def test_fold_worker_checkpoints_predictions_and_resume_reuses_them(self):
        from ml.pipeline.run_agrifieldnet_baseline import _load_or_run_fold

        with tempfile.TemporaryDirectory(prefix="agrifm-fold-test-") as directory:
            root = Path(directory)
            checkpoint_dir = root / "checkpoints"
            checkpoint_dir.mkdir()
            features_path = root / "features.npy"
            labels_path = root / "labels.npy"
            field_ids_path = root / "field_ids.npy"
            field_ids = np.repeat(np.arange(1, 6), 4)
            np.save(features_path, np.column_stack((field_ids, field_ids % 2)).astype(np.float32))
            np.save(labels_path, (field_ids % 2).astype(np.int64))
            np.save(field_ids_path, field_ids)
            expected_indices = np.flatnonzero(field_ids == 1)
            options = {
                "run_id": "test-run",
                "run_fingerprint": "fingerprint",
                "checkpoint_dir": checkpoint_dir,
                "progress_path": root / "progress.jsonl",
                "features_path": features_path,
                "labels_path": labels_path,
                "field_ids_path": field_ids_path,
                "test_fields": [1],
                "expected_test_indices": expected_indices,
                "fold_index": 0,
                "seed": 42,
                "n_estimators": 3,
                "n_jobs": 1,
                "timeout_seconds": 30,
                "checkpoint_name": "fold-00",
            }

            first, _ = _load_or_run_fold(**options, resume=False)
            resumed, _ = _load_or_run_fold(**options, resume=True)
            self.assertTrue(np.array_equal(first, resumed))
            self.assertTrue((checkpoint_dir / "fold-00.npz").is_file())

    def test_fold_worker_timeout_terminates_the_worker(self):
        import sys

        from ml.pipeline.run_agrifieldnet_baseline import run_worker_with_timeout

        with tempfile.TemporaryDirectory(prefix="agrifm-timeout-test-") as directory:
            with self.assertRaisesRegex(TimeoutError, "exceeded its"):
                run_worker_with_timeout(
                    [sys.executable, "-c", "import time; time.sleep(5)"],
                    timeout_seconds=1,
                    log_path=Path(directory) / "worker.log",
                )

    def test_macro_f1_variants_distinguish_present_and_all_classes(self):
        from ml.pipeline.run_agrifieldnet_baseline import (
            add_baseline_macro_f1_metrics,
            macro_f1_variants,
        )

        result = macro_f1_variants(
            predictions=np.asarray([1, 1, 2]),
            labels=np.asarray([1, 2, 2]),
        )
        self.assertIn("present_classes", result)
        self.assertIn("all_13_classes", result)
        self.assertEqual(len(result["all_13_classes"]["class_ids"]), 13)
        self.assertAlmostEqual(result["present_classes"]["macro_f1"], 2 / 3)
        self.assertAlmostEqual(result["all_13_classes"]["macro_f1"], (2 / 3 + 2 / 3) / 13)
        self.assertEqual(result["all_13_classes"]["class_support"]["6"], 0)
        metrics = add_baseline_macro_f1_metrics({}, result)
        self.assertEqual(metrics["macro_f1"], result["present_classes"]["macro_f1"])
        self.assertEqual(metrics["macro_f1_all_13_classes"], result["all_13_classes"]["macro_f1"])

    def test_field_adjacency_is_a_centroid_diagnostic_not_spatial_generalization(self):
        from ml.pipeline.run_agrifieldnet_baseline import field_adjacency_report

        report = field_adjacency_report(
            {
                "1": {"crs": "EPSG:6933", "points": [(0.0, 0.0)]},
                "2": {"crs": "EPSG:6933", "points": [(3.0, 4.0)]},
                "3": {"crs": "EPSG:6933", "points": [(100.0, 100.0)]},
            },
            train_field_ids=[1, 3],
            test_field_ids=[2],
        )

        self.assertEqual(report["classification"], "field-level holdout")
        self.assertEqual(report["nearest_train_test_centroid_distance"], 5.0)
        self.assertFalse(report["field_id_separation_sufficient_for_spatial_generalization"])
        self.assertEqual(report["spatial_generalization_claim"], "NOT_SUPPORTED")

    def test_field_bootstrap_keeps_duplicate_field_draws_in_the_resample(self):
        from ml.pipeline.run_agrifieldnet_baseline import field_bootstrap_metrics

        predictions = np.asarray([1, 1, 1, 1, 2, 2, 2])
        labels = np.asarray([1, 1, 1, 1, 1, 1, 1])
        field_ids = np.asarray([10, 10, 10, 10, 20, 20, 30])
        result = field_bootstrap_metrics(
            predictions,
            labels,
            field_ids,
            class_ids=[1, 2],
            class_names=["Wheat", "Rice"],
            n_resamples=20,
            seed=4,
        )

        rng = np.random.default_rng(4)
        accuracies = []
        unique_fields = np.unique(field_ids)
        for _ in range(20):
            sampled = rng.integers(0, 3, size=3)
            true_positive = sum(
                np.count_nonzero((field_ids == unique_fields[index]) & (predictions == 1))
                for index in sampled
            )
            sampled_count = sum(
                np.count_nonzero(field_ids == unique_fields[index])
                for index in sampled
            )
            accuracies.append(true_positive / sampled_count)
        expected = np.quantile(np.asarray(accuracies), [0.025, 0.975])
        actual = result["confidence_intervals"]["overall_accuracy"]
        self.assertAlmostEqual(actual["lower"], expected[0])
        self.assertAlmostEqual(actual["upper"], expected[1])
        self.assertTrue(result["duplicate_sampled_fields_preserve_multiplicity"])


class FoundationReadinessTests(unittest.TestCase):
    def test_pinned_model_registry_is_explicit_and_blocked(self):
        from ml.adapters import list_pinned_model_readiness

        readiness = list_pinned_model_readiness()
        self.assertEqual(readiness["count"], 4)
        self.assertFalse(readiness["supported"])
        self.assertTrue(all(item["status"] == "BLOCKED" for item in readiness["items"]))
        ids = {item["model_id"] for item in readiness["items"]}
        self.assertEqual(ids, {"prithvi", "satmae", "croma", "resnet"})
        for item in readiness["items"]:
            self.assertTrue(item["checkpoint_url"])
            self.assertEqual(len(item["checkpoint_sha256"]), 64)
            self.assertTrue(item["license"])
            self.assertTrue(item["license_url"])
            self.assertTrue(item["expected_bands"])
            self.assertEqual(len(item["expected_input_size"]), 2)


class SpatialBlockMechanismTests(unittest.TestCase):
    def test_spatial_block_dry_run_is_stable_and_has_no_overlap(self):
        from ml.pipeline.spatial_blocks import build_spatial_block_dry_run

        with tempfile.TemporaryDirectory(prefix="agrifm-block-test-") as directory:
            raster_path = Path(directory) / "mechanism.tif"
            profile = {
                "driver": "GTiff",
                "height": 256,
                "width": 256,
                "count": 1,
                "dtype": "uint16",
                "crs": "EPSG:32644",
                "transform": rasterio.transform.from_origin(100, 100, 10, 10),
            }
            with rasterio.open(raster_path, "w", **profile) as raster:
                raster.write(np.ones((1, 256, 256), dtype=np.uint16))

            first = build_spatial_block_dry_run([raster_path], block_pixels=64, buffer_pixels=16, seed=42)
            second = build_spatial_block_dry_run([raster_path], block_pixels=64, buffer_pixels=16, seed=42)
            self.assertEqual(first["train_chip_ids"], second["train_chip_ids"])
            self.assertEqual(first["test_chip_ids"], second["test_chip_ids"])
            self.assertEqual(first["train_test_overlap"], 0)
            self.assertFalse(first["leakage_detected"])
            self.assertEqual(first["duplicate_chip_ids"], 0)
            self.assertEqual(first["geometric_train_test_overlap_count"], 0)
            self.assertEqual(first["buffer_violation_count"], 0)
            self.assertEqual(first["maximum_requested_buffer_meters"], 160)
            self.assertEqual(first["status"], "MECHANISM_DRY_RUN")


if __name__ == "__main__":
    unittest.main()
