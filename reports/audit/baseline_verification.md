# AgriFieldNet Baseline Verification

**Current Phase 3 status: SCALED ALL-TILE CROSS-VALIDATION COMPLETED; the approved six-class, five-region foundation-model comparison remains blocked.**

## Dataset preflight

- Dataset: AgriFieldNet Competition v1.0.
- License recorded in the local import manifest: CC-BY-4.0.
- Inventory: 17,644 objects, 330,986,506 bytes (0.308 GiB).
- Training labels: 1,165 raster tiles; the local `train_labels` inventory contains 2,330 matching files, consisting of label and field-ID rasters.
- No new download was performed.
- Source: [AgriFieldNet dataset page](https://source.coop/radiantearth/agrifieldnet-competition/) and [CC BY 4.0 license](https://creativecommons.org/licenses/by/4.0/).

## Revised Phase 3 smoke test

- Run ID: `14e38b18-850b-486f-95ec-e6dec8a90046`
- Status: **SMOKE_TEST**; 3 of 1,165 available training tiles, up to 100 sampled pixels per tile, 10 trees, seed 42.
- Field-level holdout: 10 train fields and 2 test fields; 124 train pixels and 71 test pixels. It is not spatial generalization.
- Overall accuracy: `0.19718309859154928`
- mIoU: `0.09859154929577464`
- Present-class macro F1: `0.16470588235294117`
- All-13-class macro F1: `0.025339366515837104`
- Weighted F1: `0.06495443247721623`
- Report artifact: `D:\AgriFM-assets\evaluations\phase3-smoke\agrifieldnet_spectral_rf_report.json`
- Model artifact: `D:\AgriFM-assets\evaluations\phase3-smoke\agrifieldnet_spectral_rf.joblib`
- Predictions artifact: `D:\AgriFM-assets\evaluations\phase3-smoke\agrifieldnet_cross_validation_predictions.npz`

These are smoke-test metrics only. They are not results for the approved five-region, six-class study and do not evaluate a foundation model.

## Scaled all-tile grouped cross-validation

- Run ID: `78b3b2c8-16bb-462a-83f5-19992881fb09`
- Status: **CROSS_VALIDATED_BASELINE** for the separate AgriFieldNet benchmark.
- Configuration: all 1,165 tiles; up to 1,000 pixels/tile and 100 pixels/field (seeded, class-stratified); 100 trees; five grouped field-ID folds; seed 42; `n_jobs=-1`; 3,600-second per-fold timeout.
- Sample: 171,738 pixels from 5,551 field IDs.
- Report with fold-level class support, confidence intervals, and input hashes: `D:\AgriFM-assets\evaluations\phase3-cv-scaled\agrifieldnet_spectral_rf_report.json`
- Progress: `D:\AgriFM-assets\evaluations\phase3-cv-scaled\progress.jsonl`
- Checkpoints: `D:\AgriFM-assets\evaluations\phase3-cv-scaled\checkpoints\`
- Metrics (mean ± sample SD across folds): overall accuracy `0.567351 ± 0.010579`; present-class macro F1 `0.275673 ± 0.019146`; all-13-class macro F1 `0.271033 ± 0.013155`; weighted F1 `0.576866 ± 0.012452`; mIoU `0.188770 ± 0.009948`.
- Field-ID cluster-bootstrap 95% CIs from 1,000 resamples are in the report. Fold 3 has no support for source class 16, so its present-class and all-13-class macro F1 differ.
- Profile: tile discovery 23.396 s; raster sampling/centroid preparation 206.963 s; holdout diagnostic fit/predict 45.897 s; fold workers 12.272–14.434 s. This run completed in about six minutes of measured evaluation time. The previous uninstrumented over-one-hour attempt cannot be retrospectively attributed to one stage.
- Integrity checks passed: all per-fold class-support totals equal test-pixel counts; OOF prediction count equals sample count; fold field overlap is zero; 1,000 bootstrap resamples are present; report artifact hashes match; state is `COMPLETED`.
- Scope limitation: this is grouped by field ID, not geographic spatial validation, and it is not evidence for the approved six-class comparison.

## Reduced all-tile grouped cross-validation

- Run ID: `d998d050-20f4-4a42-8c8b-48b7890b3b82`
- Status: **CROSS_VALIDATED_BASELINE**, reduced profile only.
- Configuration: 1,165 tiles, up to 100 pixels per tile, class-stratified 25-pixel per-field cap, 20 trees, five grouped field-ID folds, seed 42, `n_jobs=-1`.
- Sample: 70,881 pixels and 5,489 field IDs.
- Report and per-fold supports: `D:\AgriFM-assets\evaluations\phase3-cv-reduced-v2\agrifieldnet_spectral_rf_report.json`
- Progress: `D:\AgriFM-assets\evaluations\phase3-cv-reduced-v2\progress.jsonl`
- Checkpoints: `D:\AgriFM-assets\evaluations\phase3-cv-reduced-v2\checkpoints\`
- Metrics: overall accuracy `0.562123 ± 0.014612`; present-class macro F1 `0.265751 ± 0.008248`; all-13-class macro F1 `0.265751 ± 0.008248`; weighted F1 `0.574946 ± 0.014070`; mIoU `0.184261 ± 0.007776`.
- Field-ID bootstrap intervals are in the report; each uses 1,000 resamples. Full per-fold class-ID support is recorded in the report and [`latest_run.md`](../evaluation/latest_run.md).
- Profiling: tile discovery 76.919 s, raster sampling/centroid preparation 1,003.885 s, holdout diagnostic fit/predict 43.022 s, CV fold workers 5.681–7.302 s each. This reduced run indicates data preparation dominates.
- Interpretation: field-ID folds and field bootstrap are not spatial-generalization evidence. This reduced run is not the final scaled benchmark or the approved six-class study.

## Preserved pre-Phase-3 smoke test

The original small run remains at `D:\AgriFM-assets\evaluations\smoke\agrifieldnet_spectral_rf_report.json`. A matching, run-ID-bearing report is available at `D:\AgriFM-assets\evaluations\smoke-v2\agrifieldnet_spectral_rf_report.json`.

- Run ID: `0fd2496d-1b40-44fa-a206-c9bd26d3c5ba`
- Status: **smoke test only**
- Test sample: 71 pixels from 2 test fields; 3 tiles, 100 sampled pixels per tile, seed 42, 10 trees.
- Classification: **field-level holdout**; not spatial generalization.
- Overall accuracy: `0.19718309859154928`
- Historical saved macro F1: `0.16470588235294117`
- Weighted F1: `0.06495443247721623`
- mIoU: `0.09859154929577464`
- Report artifact: `D:\AgriFM-assets\evaluations\smoke-v2\agrifieldnet_spectral_rf_report.json`
- Model artifact: `D:\AgriFM-assets\evaluations\smoke-v2\agrifieldnet_spectral_rf.joblib`
- Prediction artifact: `D:\AgriFM-assets\evaluations\smoke-v2\agrifieldnet_test_predictions.npz`
- Split artifact: `D:\AgriFM-assets\evaluations\smoke-v2\agrifieldnet_field_holdout_split.json`

These are historical smoke-test metrics, not metrics from the revised Phase 3 runner. The saved report does not include the new present-class/all-13-class macro-F1 variants, field bootstrap intervals, or centroid-adjacency diagnostic. Those must be generated by a fresh run before they can be reported.

## Implementation verified by tests and smoke run

- Deterministic grouped field-ID K-fold with a five-fold minimum and per-fold support for all 13 classes.
- Fold mean and sample standard deviation summaries.
- Present-ground-truth-class and all-13-class macro-F1; the all-class metric assigns zero to absent classes. The baseline report labels the selected present-class macro-F1 explicitly.
- Field-cluster bootstrap confidence intervals that preserve repeated field draws.
- Nearest train/test field-centroid distance in EPSG:6933, labeled as a proximity diagnostic. Field-ID separation is explicitly insufficient to claim spatial generalization.
- Smoke and cross-validated status labels in baseline reports and API/dashboard responses.

The earlier uninstrumented full-size attempt was stopped after over an hour without a final report or artifacts; it has no stage timings or valid metrics. The reduced and scaled instrumented runs both completed with progress logs and resumable per-fold checkpoints. The saved real-data spatial-block mechanism dry run is audited separately in [`spatial_split_verification.md`](./spatial_split_verification.md).
