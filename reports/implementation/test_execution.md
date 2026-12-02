# Test Execution and Counts

**Status: code and UI validation completed; one authorized-data fixture remains unavailable.**

| Test category | Discovered | Passed | Failed | Skipped | Status |
|---|---:|---:|---:|---:|---|
| Python unittest discovery | 49 | 48 | 0 | 1 | Passed |
| API script (`npm.cmd run test:api`) | 49 | 48 | 0 | 1 | Passed; runs the same Python discovery suite |
| Browser/UI (`npm.cmd run test:ui`) | 14 | 14 | 0 | 0 | Passed |
| Production build (`npm.cmd run build`) | — | — | 0 | — | Passed |
| AgriFieldNet smoke benchmark | — | — | 0 | — | Completed; smoke-test scope only |
| AgriFieldNet spatial-block mechanism dry run | — | — | 0 | — | Audited; no leakage detected |

The browser suite ran with FastAPI pointed at a temporary SQLite database and `AGRIFM_ASSET_ROOT=D:\AgriFM-assets`. The first run omitted the asset-root setting, leaving the local-import button disabled; the full suite passed after correcting the test-service configuration.

## Known dataset-dependent test

The conditional real-data case is `tests/test_crop_recommendation.py::CropRecommendationTests::test_dataset_loads_all_expected_features`. It was skipped because the authorized `crop_dataset_rag_ready.json` fixture is unavailable at the configured `AGRIFM_DATA_ROOT` (default: `ml/data`). A skip is not a successful real-data validation.

The documented command is:

```powershell
$env:AGRIFM_DATA_ROOT = "D:\path\to\authorized\real-data"
.\.venv\Scripts\python.exe -m unittest tests.test_crop_recommendation.CropRecommendationTests.test_dataset_loads_all_expected_features
```

The fixture must already be authorized and present; do not generate or substitute synthetic data. The test checks 2,200 rows, 22 labels, and seven features.

## Still in progress or blocked

- The all-available-tile grouped field-ID cross-validation benchmark was stopped after running for over an hour without producing a final report or artifacts. No full-run metrics are claimed.
- The authorized crop recommendation fixture is still required to validate that conditional real-data case.
- Research AOIs, target-class labels, and foundation-model inputs remain owner/data dependent; smoke and mechanism tests do not unblock those requirements.
