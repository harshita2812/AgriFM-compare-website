# AgriFieldNet Baseline Verification

**Status:** PARTIALLY VERIFIED

## Scope

Verified experiment: `agrifieldnet-13-class-spectral-pixel-baseline`

Run ID: `0fd2496d-1b40-44fa-a206-c9bd26d3c5ba`

This is a separate technical benchmark. It is not the approved six-class, five-region foundation-model comparison.

## Dataset facts

- Source: AgriFieldNet Competition v1.0.
- License: CC-BY-4.0.
- Source states: Uttar Pradesh, Rajasthan, Odisha, and Bihar.
- Imagery: 12-band Sentinel-2 at a 10 m grid; source rasters are uint8.
- Ground truth: IDinsight Data on Demand field survey curated by Radiant Earth.
- Training raster inventory: 1,165 class masks and 1,165 field-ID rasters.
- Test inventory: 707 field-ID rasters, but no public test class masks.
- Full training label pixel counts are recorded in `docs/agrifieldnet_validation.json`.
- Cotton is absent.
- Reflectance calibration is not documented by the source.

The raster structure audit found all 1,165 training class/field grids aligned and no source raster read errors.

## Bands and masking

The runner uses B02, B03, B04, B05, B06, B07, B08, B8A, B11, and B12. Label value zero and field-ID value zero are excluded. The improved run also excludes pixels where any selected band is zero or non-finite.

No B01 or B09 values are used by the model.

## Split verification

- Method: global field-ID holdout.
- Seed: 42.
- Sampling: random, seeded, without replacement, at most 100 pixels per tile for the smoke run.
- Train fields: 10.
- Test fields: 2.
- Train/test field-ID overlap: 0.
- Train pixels: 124.
- Test pixels: 71.

This verifies a field-level holdout for the smoke sample. It does not establish geographic or spatial-block independence.

## Metrics independently recalculated

The saved predictions were reloaded and recalculated with the saved class schema:

- Overall accuracy: `0.19718309859154928`
- Macro F1: `0.16470588235294117`
- Weighted F1: `0.06495443247721623`
- mIoU: `0.09859154929577464`

The values match the saved report. These counts are based on 71 test pixels across 2 test fields and must not be generalized.

## Artifact verification

- Joblib artifact exists and reloads.
- The model reports 10 input features.
- Artifact metadata reports 10 features.
- Artifact SHA-256: `7466421b7ce992e0ec7e1b90c11bdcd4b983217e77ea095c836b2122809ec395`.
- Prediction SHA-256: `2b28e94014403c3c144903f2a83edea24773088a33af687c221b3d6de8daa28c`.
- Split manifest SHA-256: `ac84d69ab798aa738f8e56e7ba061c0141e358de5315b8d7815e03a93c310e92`.

## Findings

| Finding | Status |
|---|---|
| Actual commit/head is c8a2917 | VERIFIED |
| Dataset manifest and license metadata exist | VERIFIED |
| Raster and label alignment was checked | VERIFIED |
| Field-ID split has no overlap | VERIFIED |
| Saved metrics match recalculation | VERIFIED |
| Joblib reload and feature count match | VERIFIED |
| Artifact/prediction/split hashes match bytes | VERIFIED |
| Weighted F1 and prediction persistence exist | VERIFIED |
| Spatial-block independence | FAILED for this experiment |
| Regional generalization claim | BLOCKED |
| Approved six-class claim | BLOCKED |
| Foundation-model comparison | BLOCKED |
