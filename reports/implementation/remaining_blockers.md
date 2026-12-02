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

## Evaluation-night update (2026-12-02)

- Item 6 above is resolved: the all-tile grouped field-ID CV completed (run `78b3b2c8-16bb-462a-83f5-19992881fb09`; see [`latest_run.md`](../evaluation/latest_run.md)).
- Item 5 is partly resolved, **for the AgriFieldNet 13-class linear probe only**:
  - ResNet-50 and Prithvi-EO-2.0-300M load with runtime SHA-256 verification and strict key matching (`ml/pipeline/frozen_encoders.py`). They were evaluated as frozen encoders with a linear head.
  - SatMAE and CROMA remain **BLOCKED**: no adapter was implemented in the timebox, and CROMA's radar branch has no Sentinel-1 input in AgriFieldNet.
  - No six-class segmentation head exists.
- Item 7: commits were made locally. Nothing was pushed.

## Six-class, five-region study: owner-decision checklist (future work)

None of these has been decided, and nothing below has been run. The same list is served by `GET /api/methodology` (`owner_decisions`) and shown on the Methodology page under "future work".

- [ ] **1. AOI boundary source for Punjab.** Recommended default: an authoritative government or published administrative boundary, with its source and version recorded.
- [ ] **2. AOI boundary source for Western Uttar Pradesh.** Recommended default: a supervisor-approved district set or polygon, not inferred from Delhi/NCR or a centre point.
- [ ] **3. AOI boundary source for Maharashtra.** Recommended default: approved districts or a published polygon with explicit provenance.
- [ ] **4. AOI boundary source for Karnataka.** Recommended default: approved districts or a published polygon with explicit provenance.
- [ ] **5. AOI boundary source for Bihar.** Recommended default: approved districts or a published polygon with explicit provenance.
- [ ] **6. Cotton handling.** Recommended default: obtain licensed, independent Cotton ground truth before adding Cotton.
- [ ] **7. Target class schema.** Recommended default: keep Wheat/Rice/Cotton/Sugarcane/Maize/other until compatible data is identified.
- [ ] **8. Label source.** Recommended default: independently collected, licensed, spatially assigned ground truth, not model-derived land-cover maps.

Once all eight are recorded in a study manifest (AOI geometry hashes, class schema, label/imagery/split manifests, model checkpoint mapping, and block bootstrap enabled), run this command:

```powershell
.\.venv\Scripts\python.exe -m ml.pipeline.research_evaluation D:\AgriFM-assets\study\six_class_manifest.json --output D:\AgriFM-assets\evaluations\six-class\preflight.json
```

Until then the command exits with code 2 and lists the blockers. It is a fail-closed preflight only: the six-class training and evaluation runner that would follow it is future work and has not been written. No six-class metric has been produced or estimated.

## The 11 readiness blockers shown in the UI (Wheat · Punjab, all four models)

The Compare page's "Check readiness & create evaluation job" button records these blockers verbatim. They are produced by `build_readiness` in `apps/api/asset_inventory.py` (regenerated 2026-12-03). Each one is a concrete prerequisite behind the eight owner decisions above:

1. No imagery was downloaded; Sentinel catalog licensing and the Western-UP study AOI remain unresolved.
2. CropHarvest file is checksum-verified, but it does not provide verified ground-truth labels for this five-crop study: its labels are generalized/binary and exact AOI overlap is unconfirmed. Register task-matched field labels and verify their coordinates against the selected AOI.
3. No approved task or geographic train/test split file exists.
4. No task-specific segmentation adapter is registered for Prithvi-EO-2.0-300M.
5. No registered dataset is verified as compatible with this five-crop task and region.
6. No approved GeoJSON study polygon is registered for this region.
7. Leakage checks cannot pass until validated spatial split assignments exist.
8. No owner-approved task, label schema, metric configuration and split protocol are bound to an evaluation manifest.
9. No task-specific segmentation adapter is registered for SatMAE.
10. No task-specific segmentation adapter is registered for CROMA.
11. No task-specific segmentation adapter is registered for ResNet-50.

A job that is then cancelled reads **CANCELLED**. This is by design: the job is stopped before inference, no model is loaded, and no metric is calculated. Real (13-class AgriFieldNet) evaluations are shown on the Compare page.

THE ORIGINAL SIX-CLASS, FIVE-REGION FOUNDATION-MODEL COMPARISON HAS NOT YET BEEN COMPLETED.
