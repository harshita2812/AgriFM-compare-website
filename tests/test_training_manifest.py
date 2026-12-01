import json
from pathlib import Path

from ml.train_integrated_agriculture import AGRonomic_FEATURES, TARGET_PROXY_COLUMNS
from apps.api.main import DATASETS


ROOT = Path(__file__).resolve().parents[1]


def test_synthetic_crop_artifact_is_invalidated_and_not_a_selectable_model():
    manifest = json.loads((ROOT / "ml/artifacts/integrated_training_manifest.json").read_text(encoding="utf-8"))
    model = next(row for row in manifest["supervised_models"] if row["task"] == "supervised_crop_type")
    assert model["data_status"] == "synthetic data, not validated"
    assert model["evaluation_status"] == "invalidated_target_leakage"
    assert set(model["target_leakage_columns"]) == TARGET_PROXY_COLUMNS
    assert model["test_accuracy"] is None
    assert model["macro_f1"] is None
    assert TARGET_PROXY_COLUMNS.isdisjoint(AGRonomic_FEATURES)


def test_calendar_model_is_described_as_a_prior_not_an_observation():
    manifest = json.loads((ROOT / "ml/artifacts/integrated_training_manifest.json").read_text(encoding="utf-8"))
    calendar = next(row for row in manifest["supervised_models"] if row["task"] == "district_crop_calendar_prior")
    assert calendar["output_interpretation"] == "priors, not observations"
    public_catalog_entry = next(row for row in DATASETS if row["id"] == "crop-calendar")
    assert public_catalog_entry["type"] == "Seasonal context priors, not observations"


def test_sentinel_reference_uses_verified_copernicus_open_data_terms():
    lock = json.loads((ROOT / "assets.lock.json").read_text(encoding="utf-8"))
    for asset_id in ("sentinel-1-grd-earth-search", "sentinel-2-l2a-earth-search"):
        row = next(item for item in lock["reference_sources"] if item["id"] == asset_id)
        assert "free, full and open" in row["license"]
        assert row["license_url"] == "https://dataspace.copernicus.eu/terms-and-conditions"
