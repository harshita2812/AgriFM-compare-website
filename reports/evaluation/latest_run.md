# Latest Available AgriFieldNet Run

## Completed frozen-encoder linear-probe comparison (2026-12-02)

- Probe run ID: `b80445c0-14cb-4b6d-ab64-9f63fae8989d`
- Status: **FROZEN_ENCODER_LINEAR_PROBE** on the separate 13-class AgriFieldNet benchmark. This is not the approved six-class, five-region study and not spatial generalisation.
- Command:
  `python -m ml.pipeline.run_frozen_probe_comparison --dataset-root D:\AgriFM-assets\data\raw\agrifieldnet-competition\v1.0 --asset-root D:\AgriFM-assets --output-dir D:\AgriFM-assets\evaluations\phase4-frozen-probe --reference-report D:\AgriFM-assets\evaluations\phase3-cv-reduced-v2\agrifieldnet_spectral_rf_report.json --max-iter 1000`
- Sample and folds: the same 70,881 pixels from 5,489 fields and the same five grouped field-ID folds (seed 42) as RF run `d998d050…`. `sample_identity_with_reference.matches = true`: pixel count, field count, and every fold's test pixels and test field IDs are equal.
- Head: StandardScaler + multinomial LogisticRegression (C = 1.0, fixed, lbfgs, `max_iter=1000`), fitted on training folds only. All 15 encoder-fold fits converged (Prithvi 510–573 iterations).
- Encoders: frozen, with a runtime SHA-256 check and strict key loading.
  - ResNet-50 uses `layer3` and RGB = B04/B03/B02.
  - Prithvi-EO-2.0-300M uses its final encoder norm on bands B02/B03/B04/B8A/B11/B12, one time step, resized 256→224.
  - AgriFieldNet bands are uint8, so both encoders get label-free dataset band z-scores instead of the published reflectance normalisation (documented limitation).
- Reports, OOF predictions and feature caches: `D:\AgriFM-assets\evaluations\phase4-frozen-probe\agrifieldnet_probe_<model>_report.json`.
- Runtime: about 77 minutes on CPU to encode all 1,161 tiles that had sampled pixels; the probe heads took 13.3 minutes (8-core CPU, 5.9 GB RAM).

The table below is output by `python scripts/summarize_benchmark.py`, read verbatim from the report files:

| Model | Method | Accuracy | Macro F1 (present) | Weighted F1 | mIoU | Provenance | Run ID |
|---|---|---:|---:|---:|---:|---|---|
| Spectral bands (10) + Random Forest | random forest on 10 spectral bands | 0.562 ± 0.015 [0.551, 0.573] | 0.266 ± 0.008 [0.257, 0.278] | 0.575 ± 0.014 [0.563, 0.586] | 0.184 ± 0.008 [0.178, 0.193] | verified | `d998d050-20f4-4a42-8c8b-48b7890b3b82` |
| Spectral bands (10) + linear head | linear probe (no encoder) | 0.585 ± 0.010 [0.571, 0.599] | 0.180 ± 0.003 [0.175, 0.185] | 0.519 ± 0.009 [0.503, 0.535] | 0.133 ± 0.004 [0.129, 0.138] | verified | `b80445c0-14cb-4b6d-ab64-9f63fae8989d` |
| ResNet-50 ImageNet (frozen) + linear head | frozen encoder + linear probe | 0.520 ± 0.009 [0.506, 0.533] | 0.256 ± 0.016 [0.240, 0.279] | 0.516 ± 0.011 [0.501, 0.529] | 0.170 ± 0.009 [0.159, 0.185] | verified | `b80445c0-14cb-4b6d-ab64-9f63fae8989d` |
| Prithvi-EO-2.0-300M (frozen) + linear head | frozen encoder + linear probe | 0.557 ± 0.007 [0.544, 0.572] | 0.271 ± 0.012 [0.254, 0.290] | 0.555 ± 0.007 [0.540, 0.569] | 0.185 ± 0.009 [0.172, 0.196] | verified | `b80445c0-14cb-4b6d-ab64-9f63fae8989d` |
| SatMAE ViT-Base | frozen encoder + linear probe | Blocked | Blocked | Blocked | Blocked | not run | `b80445c0-14cb-4b6d-ab64-9f63fae8989d` |
| CROMA base | frozen encoder + linear probe | Blocked | Blocked | Blocked | Blocked | not run | `b80445c0-14cb-4b6d-ab64-9f63fae8989d` |

Cells: mean ± sample SD over 5 grouped field-ID folds [field-ID cluster bootstrap 95% CI, 1,000 resamples]. CPU encoder time per 256×256 tile (batch 1): ResNet-50 195.24 ms; Prithvi 2,086.13 ms.

**Interpretation:** the macro-F1 intervals of the spectral RF, ResNet-50 and Prithvi overlap, so no winner is claimed.

**SatMAE and CROMA:** blocked. No adapter was implemented in the timebox, and CROMA's radar branch has no Sentinel-1 input in AgriFieldNet.

**Superseded preliminary run:** run `db3483c5-7be2-46de-91e1-e47657e20f08` used `max_iter=300`, and the Prithvi head did not converge in any fold. It is archived under `phase4-frozen-probe\archive-maxiter300-db3483c5\` and is not served by the API.

## Completed scaled all-tile grouped cross-validation

- Run ID: `78b3b2c8-16bb-462a-83f5-19992881fb09`
- Status: **CROSS_VALIDATED_BASELINE** for the separate 13-class AgriFieldNet spectral RF benchmark; it is not the approved six-class, five-region study.
- Configuration: all 1,165 training tiles; up to 1,000 pixels per tile, seeded class-stratified cap of 100 pixels per field, 100 trees, five grouped field-ID folds, seed 42, `n_jobs=-1`, 3,600-second per-fold timeout.
- Sample: 171,738 pixels from 5,551 field IDs.
- Report (all metrics, intervals, support, file hashes): `D:\AgriFM-assets\evaluations\phase3-cv-scaled\agrifieldnet_spectral_rf_report.json`
- Progress log: `D:\AgriFM-assets\evaluations\phase3-cv-scaled\progress.jsonl`
- Completed run state/checkpoints: `D:\AgriFM-assets\evaluations\phase3-cv-scaled\cv_run_state.json` and `D:\AgriFM-assets\evaluations\phase3-cv-scaled\checkpoints\`
- Holdout-trained model artifact: `D:\AgriFM-assets\evaluations\phase3-cv-scaled\agrifieldnet_spectral_rf.joblib`
- CV predictions: `D:\AgriFM-assets\evaluations\phase3-cv-scaled\agrifieldnet_cross_validation_predictions.npz`
- CV split manifest: `D:\AgriFM-assets\evaluations\phase3-cv-scaled\agrifieldnet_grouped_field_id_cv_split.json`

| Five-fold metric | Mean | Sample standard deviation |
|---|---:|---:|
| Overall accuracy | 0.567351 | 0.010579 |
| Present-class macro F1 | 0.275673 | 0.019146 |
| All-13-class macro F1 | 0.271033 | 0.013155 |
| Weighted F1 | 0.576866 | 0.012452 |
| mIoU | 0.188770 | 0.009948 |

Field-ID cluster bootstrap, 1,000 resamples (95% interval):

| Metric | Lower | Upper |
|---|---:|---:|
| Overall accuracy | 0.555400 | 0.579035 |
| Present-class macro F1 | 0.262112 | 0.281025 |
| All-13-class macro F1 | 0.262112 | 0.281025 |
| Weighted F1 | 0.563879 | 0.589602 |
| mIoU | 0.181931 | 0.196209 |

Per-fold held-out true-label support uses AgriFieldNet source class IDs:

| Fold | Test fields | Test pixels | Present-class macro F1 | All-13-class macro F1 | Support by class ID |
|---:|---:|---:|---:|---:|---|
| 0 | 1,111 | 34,288 | 0.289259 | 0.289259 | `{"1":13385,"2":8161,"3":549,"4":6121,"5":123,"6":1415,"8":756,"9":2157,"13":512,"14":152,"15":197,"16":103,"36":657}` |
| 1 | 1,110 | 35,393 | 0.263648 | 0.263648 | `{"1":12967,"2":8496,"3":649,"4":7514,"5":96,"6":997,"8":567,"9":1969,"13":870,"14":72,"15":189,"16":4,"36":1003}` |
| 2 | 1,110 | 33,902 | 0.268407 | 0.268407 | `{"1":14048,"2":7444,"3":673,"4":7436,"5":32,"6":866,"8":301,"9":1742,"13":609,"14":151,"15":158,"16":38,"36":404}` |
| 3 | 1,110 | 33,648 | 0.301635 | 0.278432 | `{"1":14120,"2":8130,"3":461,"4":6551,"5":118,"6":1211,"8":479,"9":1189,"13":678,"14":52,"15":197,"16":0,"36":462}` |
| 4 | 1,110 | 34,507 | 0.255417 | 0.255417 | `{"1":14564,"2":7775,"3":545,"4":7148,"5":162,"6":1168,"8":465,"9":1549,"13":391,"14":22,"15":145,"16":116,"36":457}` |

Measured profiling: tile discovery 23.396 s; raster sampling and centroid preparation 206.963 s; holdout diagnostic fit/predict 45.897 s; CV fold workers 12.272–14.434 s each. The prior uninstrumented over-one-hour attempt did not log its stages, so its exact historic bottleneck cannot be established; these completed instrumented runs indicate data preparation and the extra holdout diagnostic cost more than any individual CV fold. The scaled report passed support-total, OOF-size, field-overlap, bootstrap-count, artifact-hash, prediction-hash, and completed-state checks.

## Completed reduced all-tile grouped cross-validation

- Run ID: `d998d050-20f4-4a42-8c8b-48b7890b3b82`
- Status: **CROSS_VALIDATED_BASELINE** for a reduced configuration; not the final scaled run and not the approved six-class study.
- Configuration: all 1,165 training tiles; up to 100 pixels per tile, class-stratified cap of 25 pixels per field, 20 trees, five grouped field-ID folds, seed 42, `n_jobs=-1`.
- Sample: 70,881 pixels from 5,489 field IDs.
- Report: `D:\AgriFM-assets\evaluations\phase3-cv-reduced-v2\agrifieldnet_spectral_rf_report.json`
- Progress log: `D:\AgriFM-assets\evaluations\phase3-cv-reduced-v2\progress.jsonl`
- Run state/checkpoints: `D:\AgriFM-assets\evaluations\phase3-cv-reduced-v2\cv_run_state.json` and `D:\AgriFM-assets\evaluations\phase3-cv-reduced-v2\checkpoints\`
- Model: `D:\AgriFM-assets\evaluations\phase3-cv-reduced-v2\agrifieldnet_spectral_rf.joblib`
- CV predictions: `D:\AgriFM-assets\evaluations\phase3-cv-reduced-v2\agrifieldnet_cross_validation_predictions.npz`
- CV split manifest: `D:\AgriFM-assets\evaluations\phase3-cv-reduced-v2\agrifieldnet_grouped_field_id_cv_split.json`

| Five-fold metric | Mean | Sample standard deviation |
|---|---:|---:|
| Overall accuracy | 0.562123 | 0.014612 |
| Present-class macro F1 | 0.265751 | 0.008248 |
| All-13-class macro F1 | 0.265751 | 0.008248 |
| Weighted F1 | 0.574946 | 0.014070 |
| mIoU | 0.184261 | 0.007776 |

Field-ID cluster bootstrap, 1,000 resamples (95% interval):

| Metric | Lower | Upper |
|---|---:|---:|
| Overall accuracy | 0.551363 | 0.572705 |
| Present-class macro F1 | 0.257323 | 0.277823 |
| All-13-class macro F1 | 0.257323 | 0.277823 |
| Weighted F1 | 0.563160 | 0.586230 |
| mIoU | 0.178115 | 0.193074 |

Per-fold held-out support is the count of true-label pixels; keys are the AgriFieldNet class IDs from the 13-class schema:

| Fold | Test fields | Test pixels | Present-class macro F1 | All-13-class macro F1 | Support by class ID |
|---:|---:|---:|---:|---:|---|
| 0 | 1,098 | 13,966 | 0.263969 | 0.263969 | `{"1":5558,"2":2736,"3":210,"4":3305,"5":48,"6":551,"8":123,"9":953,"13":43,"14":43,"15":170,"16":11,"36":215}` |
| 1 | 1,098 | 14,273 | 0.277831 | 0.277831 | `{"1":5415,"2":2863,"3":226,"4":3487,"5":19,"6":492,"8":100,"9":943,"13":218,"14":36,"15":121,"16":2,"36":351}` |
| 2 | 1,098 | 14,242 | 0.267226 | 0.267226 | `{"1":5387,"2":2637,"3":296,"4":3513,"5":44,"6":387,"8":215,"9":1067,"13":209,"14":30,"15":105,"16":16,"36":336}` |
| 3 | 1,098 | 14,485 | 0.254788 | 0.254788 | `{"1":5805,"2":2889,"3":287,"4":3527,"5":82,"6":375,"8":87,"9":711,"13":134,"14":3,"15":106,"16":62,"36":417}` |
| 4 | 1,097 | 13,915 | 0.264943 | 0.264943 | `{"1":5701,"2":2546,"3":221,"4":3301,"5":36,"6":518,"8":117,"9":793,"13":217,"14":13,"15":56,"16":47,"36":349}` |

Measured profiling: tile discovery 76.919 s; raster sampling and centroid preparation 1,003.885 s; holdout diagnostic fit/predict 43.022 s; five CV fold workers 5.681–7.302 s each. This reduced run indicates data preparation, not the five reduced RF folds, dominates elapsed time. The earlier uninstrumented full-size attempt has no per-stage measurements, so its exact historic bottleneck cannot be proven from that attempt.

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
