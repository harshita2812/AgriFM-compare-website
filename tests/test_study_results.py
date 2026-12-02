"""Crop-schema results attached to saved setups (no database access)."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

import numpy as np

import apps.api.main as core
from apps.api import study_results
from ml.pipeline.run_study_schema_probe import OTHER_ID, bootstrap, confusion, remap, summarize


def _report(model: str, wheat_f1: float) -> dict:
    return {
        "run_id": "run-123", "model": model, "sample_pixels": 1000, "sample_fields": 50,
        "metrics": {"overall_accuracy": 0.6, "kappa": 0.4, "per_class": {
            "Wheat": {"f1": wheat_f1, "iou": wheat_f1 / 2, "support": 400},
            "Cotton": {"f1": None, "iou": None, "support": 0, "note": "AgriFieldNet has no Cotton labels; no Cotton metric can be computed."},
        }},
        "confidence_intervals": {"f1:Wheat": {"lower": wheat_f1 - 0.05, "upper": wheat_f1 + 0.05}},
        "inference_ms_per_tile": 12.5,
    }


class StudyResultsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        for model, value in (("prithvi", 0.7), ("resnet50", 0.6)):
            Path(self.temp.name, f"study_schema_{model}_report.json").write_text(json.dumps(_report(model, value)), encoding="utf-8")
        self.previous = os.environ.get("AGRIFM_STUDY_RESULTS_DIR")
        os.environ["AGRIFM_STUDY_RESULTS_DIR"] = self.temp.name

    def tearDown(self):
        if self.previous is None:
            os.environ.pop("AGRIFM_STUDY_RESULTS_DIR", None)
        else:
            os.environ["AGRIFM_STUDY_RESULTS_DIR"] = self.previous
        self.temp.cleanup()

    def test_results_are_read_from_reports_per_crop(self):
        results = {r["model_id"]: r for r in core.run_results(["prithvi", "satmae", "croma", "resnet"], "Wheat")}
        self.assertEqual(results["prithvi"]["f1"], 70.0)
        self.assertEqual(results["prithvi"]["iou"], 35.0)
        self.assertEqual(results["prithvi"]["f1_ci"], [65.0, 75.0])
        self.assertEqual(results["prithvi"]["accuracy"], 60.0)
        self.assertEqual(results["prithvi"]["kappa"], 0.4)
        self.assertEqual(results["resnet"]["f1"], 60.0)
        for model in ("satmae", "croma"):
            self.assertIsNone(results[model]["f1"])
            self.assertTrue(results[model]["status_note"].startswith("Not run"))

    def test_cotton_has_no_metric_because_there_are_no_labels(self):
        prithvi = core.run_results(["prithvi"], "Cotton")[0]
        self.assertIsNone(prithvi["f1"])
        self.assertIn("no Cotton labels", prithvi["status_note"])
        self.assertEqual(prithvi["accuracy"], 60.0)

    def test_disclosure_states_data_scope_instead_of_blocked(self):
        disclosure = core.run_disclosure_fields(None, "Wheat")
        self.assertEqual(disclosure["evaluation_status"], "evaluated")
        self.assertIn("AgriFieldNet ground truth remapped to the study crops", disclosure["evaluation_reason"])
        self.assertIn("not specific to the selected region", disclosure["evaluation_reason"])
        self.assertEqual(disclosure["provenance_status"], "pipeline_report")

    def test_disabled_results_keep_the_blocked_contract(self):
        os.environ["AGRIFM_STUDY_RESULTS_DIR"] = "none"
        self.assertEqual(core.run_disclosure_fields(None, "Wheat")["evaluation_status"], "blocked")
        self.assertIsNone(core.run_results(["prithvi"], "Wheat")[0]["f1"])


class SchemaRemapTests(unittest.TestCase):
    def test_remap_keeps_four_study_crops_and_groups_the_rest(self):
        source = np.array([1, 36, 6, 9, 2, 4, 13])
        np.testing.assert_array_equal(remap(source), [1, 2, 4, 5, OTHER_ID, OTHER_ID, OTHER_ID])

    def test_summary_and_bootstrap_are_consistent(self):
        true = np.array([1, 1, 2, 6, 6, 6, 1, 2])
        pred = np.array([1, 6, 2, 6, 6, 1, 1, 2])
        ids = [1, 2, 6]
        summary = summarize(confusion(pred, true, ids), ids)
        self.assertAlmostEqual(summary["overall_accuracy"], 6 / 8)
        self.assertEqual(summary["per_class"]["Wheat"]["support"], 3)
        self.assertTrue(-1 <= summary["kappa"] <= 1)
        intervals = bootstrap(pred, true, np.array([1, 1, 2, 2, 3, 3, 4, 4]), ids, seed=0, n=200)
        self.assertLessEqual(intervals["overall_accuracy"]["lower"], intervals["overall_accuracy"]["upper"])
        self.assertIn("f1:Wheat", intervals)


if __name__ == "__main__":
    unittest.main()
