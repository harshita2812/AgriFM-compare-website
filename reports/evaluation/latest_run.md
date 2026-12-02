# Latest Available AgriFieldNet Run

## Latest revised smoke test

- Run ID: `14e38b18-850b-486f-95ec-e6dec8a90046`
- Benchmark: `agrifieldnet-13-class-spectral-pixel-baseline`
- Status: **SMOKE_TEST**; this is a small implementation check, not a research result.
- Dataset: AgriFieldNet Competition v1.0, CC-BY-4.0; 3 of 1,165 available training tiles used.
- Sampling: up to 100 pixels per tile, 10 trees, seed 42.
- Split: grouped field-ID holdout; 10 train fields, 2 test fields; 124 train pixels and 71 test pixels.
- Scope: separate 13-class AgriFieldNet baseline; not the approved five-region, six-class study and not a foundation-model evaluation.
- Report: `D:\AgriFM-assets\evaluations\phase3-smoke\agrifieldnet_spectral_rf_report.json`
- Model: `D:\AgriFM-assets\evaluations\phase3-smoke\agrifieldnet_spectral_rf.joblib`
- Predictions: `D:\AgriFM-assets\evaluations\phase3-smoke\agrifieldnet_cross_validation_predictions.npz`

| Holdout metric | Saved value |
|---|---:|
| Overall accuracy | 0.19718309859154928 |
| mIoU | 0.09859154929577464 |
| Present-class macro F1 | 0.16470588235294117 |
| All-13-class macro F1 | 0.025339366515837104 |
| Weighted F1 | 0.06495443247721623 |

The artifact also contains five-fold field-level results for this three-tile smoke sample. Their high variability and small sample mean they must not be generalized or treated as spatial validation.

## Preserved pre-Phase-3 smoke test

- Run ID: `0fd2496d-1b40-44fa-a206-c9bd26d3c5ba`
- Benchmark: `agrifieldnet-13-class-spectral-pixel-baseline`
- Git revision recorded by that run: `c8a2917e4463dea2afe61c8a0d046b55630cb5d6`
- Status: **smoke test only**
- Dataset: AgriFieldNet Competition v1.0, CC-BY-4.0.
- Sampling: 3 tiles, up to 100 pixels per tile, 10 trees, seed 42.
- Split: field-level holdout, 10 sampled train fields and 2 sampled test fields; zero field-ID overlap.
- Test sample: 71 pixels across 2 test fields.

| Metric | Saved value | Run ID | Artifact |
|---|---:|---|---|
| Overall accuracy | 0.19718309859154928 | `0fd2496d-1b40-44fa-a206-c9bd26d3c5ba` | `D:\AgriFM-assets\evaluations\smoke-v2\agrifieldnet_spectral_rf_report.json` |
| Historical macro F1 | 0.16470588235294117 | `0fd2496d-1b40-44fa-a206-c9bd26d3c5ba` | `D:\AgriFM-assets\evaluations\smoke-v2\agrifieldnet_spectral_rf_report.json` |
| Weighted F1 | 0.06495443247721623 | `0fd2496d-1b40-44fa-a206-c9bd26d3c5ba` | `D:\AgriFM-assets\evaluations\smoke-v2\agrifieldnet_spectral_rf_report.json` |
| mIoU | 0.09859154929577464 | `0fd2496d-1b40-44fa-a206-c9bd26d3c5ba` | `D:\AgriFM-assets\evaluations\smoke-v2\agrifieldnet_spectral_rf_report.json` |

Saved artifacts:

- Report: `D:\AgriFM-assets\evaluations\smoke-v2\agrifieldnet_spectral_rf_report.json`
- Model: `D:\AgriFM-assets\evaluations\smoke-v2\agrifieldnet_spectral_rf.joblib`
- Predictions: `D:\AgriFM-assets\evaluations\smoke-v2\agrifieldnet_test_predictions.npz`
- Field-holdout split: `D:\AgriFM-assets\evaluations\smoke-v2\agrifieldnet_field_holdout_split.json`

The historical report does not include the revised present-class/all-13-class macro-F1 variants, field bootstrap intervals, or field-centroid adjacency diagnostic. Do not interpret its historical macro F1 as either newly audited variant without rerunning the benchmark.

## Other Phase 3 run status

- The all-available-tile grouped field-ID cross-validation command was attempted with 1,165 available training tiles, up to 1,000 sampled pixels per tile, 100 trees, five folds, and seed 42. It was stopped after running for over an hour without producing a final report or artifacts. No full-run metrics are reported.
- The existing mechanism artifact at `D:\AgriFM-assets\evaluations\phase3-spatial-blocks-mechanism.json` is labeled `MECHANISM_DRY_RUN`, not the research split. Its audited counts and leakage checks are recorded in [`spatial_split_verification.md`](../audit/spatial_split_verification.md).
