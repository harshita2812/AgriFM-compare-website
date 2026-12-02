# ML evaluation pipeline status

## Approved protocol

- Task: six-class semantic segmentation for Wheat, Rice, Cotton, Sugarcane, Maize, and other.
- Outer evaluation: leave one of the five study regions out for testing, rotating the held-out region.
- Inner validation: spatial-block cross-validation within each outer training set. Every sample manifest must provide a stable `spatial_block_id`; exact AOIs and block assignments are still pending.
- Default mode: frozen encoder with a lightweight linear/UPerNet-lite segmentation head.
- Shared seed: 42. Proposed metrics are per-class IoU/F1, mIoU, macro-F1, overall accuracy, 1,000-resample block-bootstrap 95% confidence intervals, and measured compute cost.
- Model ranking is not permitted unless uncertainty intervals support a meaningful difference.

## Current asset and runtime status

The four pinned checkpoint files and CropHarvest label archive are present on the configured D: asset drive and passed SHA-256 verification. The local runtime has CPU-only PyTorch; no CUDA GPU is available. CropHarvest's generalized/binary labels do not establish ground truth for the five crop classes, and its exact overlap with study AOIs is unknown. No Sentinel imagery chips or approved split file are available. The Western Uttar Pradesh coordinate still needs correction to the intended study AOI.

Accordingly, no `ml/manifest.json` is generated and `AGRIFM_EVALUATION_MANIFEST` remains unset. A verified file hash proves file identity only; it does not prove that the file is a suitable label source for this task.

## Implemented components

- `evaluation.py` retains the binary metrics API and adds multiclass per-class IoU/F1, mIoU, macro-F1, overall accuracy, and deterministic spatial-block bootstrap confidence intervals.
- `pipeline/splits.py` builds deterministic leave-one-region-out folds with inner spatial-block folds, checks group separation, and writes a canonical split file whose SHA-256 can be recorded.
- `adapters.py` defines the model-adapter contract and pinned-model registry. Model-specific inference remains explicitly blocked until checkpoints, licenses, preprocessing, labels, and trained segmentation heads are verified.
- API evaluation jobs remain blocked until a task-compatible imagery/label manifest and split exist. No model is loaded, inference is not run, and all saved performance metrics remain null.

## Still blocked

- Resolve the Sentinel catalog license declaration and obtain exact study AOIs, including the intended Western Uttar Pradesh location.
- Obtain appropriately licensed, spatially aligned labels for the approved six classes.
- Build and validate the imagery/label chip manifest and spatial-block IDs; only then can the split file and its hash be generated.
- Implement and verify model-specific frozen-encoder inference for each checkpoint; the shared contract and registry exist, but no model currently has a verified runnable adapter.
- Run a real-chip smoke test and full evaluation only after all assets, hashes, adapter inputs, and runtime constraints are verified.

## Separate implemented baseline

`ml/pipeline/run_agrifieldnet_baseline.py` provides a real, field-ID-held-out spectral Random Forest benchmark for AgriFieldNet. It uses 12-band multispectral inputs, reports 13-source-class metrics, and writes a real joblib artifact and JSON report. It is not a foundation-model comparison and is not evidence for the approved five-region, six-class study.

Run it with:

```powershell
.\\.venv\\Scripts\\python.exe ml\pipeline\run_agrifieldnet_baseline.py "D:\AgriFM-assets\data\raw\agrifieldnet-competition\v1.0" --output ml\artifacts
```

## Running the real-data crop fixture test

`tests/test_crop_recommendation.py::CropRecommendationTests::test_real_data_dataset_loads_all_expected_features` is a real-data test. It is skipped when `crop_dataset_rag_ready.json` is not present under `AGRIFM_DATA_ROOT` (default: `ml/data`). The skip is intentional: this test must use the authorized real 2,200-row fixture and must not synthesize or rebuild it.

Point `AGRIFM_DATA_ROOT` at the directory containing that fixture, then run:

```powershell
$env:AGRIFM_DATA_ROOT = "D:\path\to\authorized\real-data"
.\.venv\Scripts\python.exe -m unittest tests.test_crop_recommendation.CropRecommendationTests.test_real_data_dataset_loads_all_expected_features
```

The test verifies the expected seven features, 2,200 rows, and 22 observed labels. If the file is unavailable, the test remains skipped and its reason is reported; do not treat the skip as a passing real-data validation.

## Phase 3 AgriFieldNet runs

The runner checks the local import manifest's CC-BY-4.0 declaration and recorded inventory size before processing rasters. Keep outputs outside the repository and use a new directory so the original smoke report is preserved.

The runner indexes source rasters once, then writes `progress.jsonl`, deterministic sample arrays, run state, and atomic per-fold checkpoints under the output directory. Resume an interrupted run with the identical configuration and `--resume`; the saved dataset-manifest/config/runner fingerprint and sample-array hashes are checked before reuse. `--fold-timeout-seconds` bounds each model fit/predict worker. `--n-jobs -1` uses all available joblib threads, while `--max-pixels-per-field` applies a seeded class-stratified cap after per-tile sampling.

Run a clearly labeled three-tile smoke test:

```powershell
.\.venv\Scripts\python.exe ml\pipeline\run_agrifieldnet_baseline.py "D:\AgriFM-assets\data\raw\agrifieldnet-competition\v1.0" --output "D:\AgriFM-assets\evaluations\phase3-smoke" --max-tiles 3 --max-pixels-per-tile 100 --n-estimators 10 --seed 42
```

Run grouped five-fold field-ID cross-validation on all available training tiles:

```powershell
.\.venv\Scripts\python.exe ml\pipeline\run_agrifieldnet_baseline.py --config configs\agrifieldnet_baseline.json --output "D:\AgriFM-assets\evaluations\phase3-cross-validated-reduced" --max-pixels-per-tile 100 --max-pixels-per-field 25 --n-estimators 20 --n-splits 5 --seed 42 --fold-timeout-seconds 1800
```

After checking the reduced run's sampling and fold timings, scale up in a separate output directory. Resume that exact run after interruption:

```powershell
.\.venv\Scripts\python.exe ml\pipeline\run_agrifieldnet_baseline.py --config configs\agrifieldnet_baseline.json --output "D:\AgriFM-assets\evaluations\phase3-cross-validated" --max-pixels-per-tile 1000 --max-pixels-per-field 100 --n-estimators 100 --n-splits 5 --seed 42 --fold-timeout-seconds 3600
.\.venv\Scripts\python.exe ml\pipeline\run_agrifieldnet_baseline.py --config configs\agrifieldnet_baseline.json --output "D:\AgriFM-assets\evaluations\phase3-cross-validated" --max-pixels-per-tile 1000 --max-pixels-per-field 100 --n-estimators 100 --n-splits 5 --seed 42 --fold-timeout-seconds 3600 --resume
```

Run the spatial-block mechanism dry run on the AgriFieldNet B02 rasters:

```powershell
.\.venv\Scripts\python.exe ml\pipeline\spatial_blocks.py "D:\AgriFM-assets\data\raw\agrifieldnet-competition\v1.0" --output "D:\AgriFM-assets\evaluations\phase3-spatial-blocks-mechanism.json" --block-pixels 64 --buffer-pixels 16 --seed 42
```

The last command produces a **mechanism test only**, not the research split. All three outputs must be audited by run ID and artifact path before reporting metrics.
