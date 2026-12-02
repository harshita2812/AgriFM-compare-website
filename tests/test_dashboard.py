"""Pure-function tests for the overview dashboard aggregation (no database access)."""
from __future__ import annotations

import unittest
from datetime import date, timedelta

import apps.api.main  # noqa: F401  -- routers import main; load it first to avoid a circular import
from apps.api.routers.dashboard import _crop_share, _kpis, _parse_date, _weather_series


def _report(run_id: str, accuracy: float, folds: list[float], fields: int, pixels: int) -> dict:
    return {
        "run_id": run_id,
        "cross_validation_field_count": fields,
        "cross_validation_sample_count": pixels,
        "cross_validation": {
            "summary": {key: {"mean": accuracy, "std": 0.01} for key in ("overall_accuracy", "macro_f1_present", "mIoU")},
            "field_bootstrap": {"confidence_intervals": {"overall_accuracy": {"lower": accuracy - 0.01, "upper": accuracy + 0.01}}},
            "folds": [{"overall_accuracy": value, "macro_f1_present": value / 2, "mIoU": value / 3, "test_field_count": 10 + index,
                       "per_class_support_all_13": {"1": 50, "2": 30, "4": 15, "9": 3, "36": 2}}
                      for index, value in enumerate(folds)],
        },
    }


class DashboardAggregationTests(unittest.TestCase):
    def test_kpis_use_report_values_and_hide_deltas_without_previous_run(self):
        latest = _report("aaaaaaaa-1", 0.6, [0.58, 0.6, 0.62], 100, 1000)
        previous = _report("bbbbbbbb-2", 0.5, [0.5], 90, 500)
        kpis = {kpi["id"]: kpi for kpi in _kpis(latest, previous)}
        self.assertEqual(kpis["accuracy"]["value"], 0.6)
        self.assertAlmostEqual(kpis["accuracy"]["delta"], 0.1)
        self.assertEqual(kpis["accuracy"]["sparkline"], [0.58, 0.6, 0.62])
        self.assertEqual(kpis["fields"]["delta"], 10)
        self.assertEqual(kpis["fields"]["sparkline"], [10, 11, 12])
        self.assertIn("gauge", kpis["miou"])
        alone = {kpi["id"]: kpi for kpi in _kpis(latest, None)}
        self.assertIsNone(alone["accuracy"]["delta"])
        self.assertIsNone(alone["fields"]["delta"])

    def test_crop_share_names_top_three_classes_and_sums_to_100(self):
        share = _crop_share(_report("r", 0.5, [0.5, 0.5, 0.5], 10, 100))
        labels = [segment["label"] for segment in share["segments"]]
        self.assertEqual(labels[:3], ["Wheat", "Mustard", "No crop / fallow"])
        self.assertTrue(labels[3].startswith("Other"))
        self.assertEqual(sum(segment["percent"] for segment in share["segments"]), 100)
        self.assertEqual(share["total_pixels"], 300)
        self.assertEqual(_crop_share({"cross_validation": {"folds": []}})["status"], "NO_DATA")

    def test_weather_series_splits_last_and_previous_30_observed_days(self):
        today = date.today()
        days = [(today - timedelta(days=offset)).isoformat() for offset in range(64, -2, -1)]  # includes tomorrow
        asset = {"daily": {"time": days, "temperature_2m_max": list(range(len(days))), "precipitation_sum": [0.0] * len(days)}}
        series = _weather_series(asset, "temperature")
        self.assertEqual(len(series["current"]), 30)
        self.assertEqual(len(series["previous"]), 30)
        self.assertEqual(series["current"][-1]["date"], today.isoformat())  # the forecast day is excluded
        self.assertEqual(series["unit"], "°C")
        self.assertEqual(_weather_series(asset, "rainfall")["unit"], "mm")

    def test_dates_are_normalised_to_utc(self):
        self.assertEqual(_parse_date("2026-12-02 19:07:22"), "2026-12-02T19:07:22+00:00")
        self.assertEqual(_parse_date("2026-12-02T18:00:00+05:30"), "2026-12-02T12:30:00+00:00")
        self.assertIsNone(_parse_date("not a date"))
        self.assertIsNone(_parse_date(None))


if __name__ == "__main__":
    unittest.main()
