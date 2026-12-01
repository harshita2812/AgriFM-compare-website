import hashlib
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


if __name__ == "__main__":
    unittest.main()
