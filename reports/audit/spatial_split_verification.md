# Spatial Split Verification

**Status: GENERATOR IMPLEMENTED; REAL-DATA MECHANISM DRY RUN AUDITED.**

## AgriFieldNet baseline

The existing baseline uses a seeded, field-ID grouped holdout for its preserved smoke run. It has no train/test field-ID overlap, but this split is only a **field-level holdout**. It is not a spatial-block split and does not establish spatial generalization.

The revised runner adds a proximity diagnostic based on field centroids transformed to EPSG:6933. It reports the nearest train/test centroid distance and explicitly records that field-ID separation alone is insufficient to support spatial generalization. This diagnostic is not present in the preserved historical smoke report because that report predates the code change.

## Spatial-block mechanism

`ml/pipeline/spatial_blocks.py` implements stable tile/row/column block IDs, a seeded train/test assignment, a requested pixel buffer, exclusion of nearby training blocks, and checks for duplicate IDs, train/test overlap, geometric overlap, and buffer violations.

The saved AgriFieldNet B02-raster artifact is `D:\AgriFM-assets\evaluations\phase3-spatial-blocks-mechanism.json`. It is labeled `MECHANISM_DRY_RUN` and “not the research split.”

- Chips: 19,472 total; 3,943 train, 3,860 test, and 11,669 excluded by the buffer.
- Duplicate chip IDs: 0.
- Train/test ID overlap: 0; geometric overlap: 0.
- Buffer violations: 0.
- Minimum retained train/test distance: 566.7137677826189 m.
- Leakage detected: false.

These results verify the block assignment mechanism on the available AgriFieldNet rasters only. They are not evidence of an approved research split or spatial generalization for the five-region study.

## Original six-class study

Approved AOIs and compatible six-class field labels are unresolved. No research split, spatially blocked or otherwise, can be generated without those approved inputs.
