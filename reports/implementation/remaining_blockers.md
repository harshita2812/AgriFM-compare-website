# Phase 3 Status and Remaining Blockers

## Implemented

- Preserved the AgriFieldNet smoke report and made smoke-test status explicit in the API/dashboard.
- Added grouped field-ID cross-validation with at least five folds, per-fold 13-class support, fold mean/sample standard deviation, and field-level bootstrap intervals.
- Added explicitly labeled present-class and all-13-class macro-F1 variants.
- Added a field-centroid proximity diagnostic labeled **field-level holdout**, not spatial generalization.
- Implemented stable spatial blocks, seeded assignments, buffer exclusions, and leakage/overlap checks.
- Added the AgriFieldNet spatial-block mechanism dry-run command.
- Added an adapter contract and pinned checkpoint/license/input metadata. All foundation-model entries remain blocked; no random-weight inference is represented as pretrained.
- Added dashboard/API states for smoke test, cross-validated baseline, and blocked foundation-model comparison. Unrun model metrics remain null or absent.
- Documented the conditional authorized real-data fixture test and the command to run it.
- Listed and retained the temporary legacy SQLite directory.
- Documented the six-class data-source trade-offs and the eight owner decisions.

## Verified inputs and preserved run

- AgriFieldNet local import manifest: CC-BY-4.0, 17,644 inventory objects, 330,986,506 bytes (0.308 GiB).
- Local training-label directory: 2,330 matching label/field-ID files, representing 1,165 tile pairs.
- Preserved pre-Phase-3 smoke run ID: `0fd2496d-1b40-44fa-a206-c9bd26d3c5ba`.
- Smoke report and metrics artifact: `D:\AgriFM-assets\evaluations\smoke-v2\agrifieldnet_spectral_rf_report.json`.
- The smoke run used 71 test pixels from 2 test fields and must not be generalized.

## Verified in this continuation

- Python suite: 53 passed, 1 skipped, 0 failed; the skip is the unavailable authorized crop recommendation fixture.
- API script: passed; the package script invokes the same Python test discovery suite.
- Browser/UI: 14 passed, 0 failed, using the isolated SQLite database and `AGRIFM_ASSET_ROOT=D:\AgriFM-assets`.
- Next.js production build: passed.
- Three-tile AgriFieldNet smoke benchmark completed; its run ID and strict scope are recorded in [`latest_run.md`](../evaluation/latest_run.md).
- The saved AgriFieldNet spatial-block mechanism dry-run artifact was audited: 19,472 chips, zero duplicate IDs, zero train/test overlap, zero buffer violations, and no leakage detected. This is not the research split.
- The all-available-tile grouped field-ID cross-validation command was stopped after over an hour without producing a final report or artifacts; no full-run metrics are claimed.

See [`test_execution.md`](./test_execution.md) for test counts and the outstanding fixture limitation.

## Blocked research requirements

1. Owner-approved AOIs for Punjab, Western Uttar Pradesh, Maharashtra, Karnataka, and Bihar.
2. Owner decision on Cotton handling, final class schema, and label source.
3. Licensed ground truth and aligned imagery supporting the approved six classes across all five regions.
4. Real-data spatial-block dry run and validated leakage-resistant research split.
5. Verified model-specific checkpoint loading, preprocessing, trained segmentation heads, and probability inference.
6. Rerun and audit the all-available-tile grouped field-ID cross-validation benchmark in an environment where it can complete. The attempt here was stopped after over an hour without a report or artifacts. The smoke benchmark, spatial mechanism artifact audit, Python/API tests, UI tests, and production build are verified; the authorized crop recommendation fixture is still unavailable.
7. Fresh Git status and push verification. No commit or push was attempted.

THE ORIGINAL SIX-CLASS, FIVE-REGION FOUNDATION-MODEL COMPARISON HAS NOT YET BEEN COMPLETED.
