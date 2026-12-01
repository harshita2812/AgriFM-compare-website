# Remaining Blockers

## Implemented

- Real 13-class AgriFieldNet spectral Random Forest baseline.
- Deterministic field-ID holdout.
- Raster/grid alignment validation.
- Weighted, macro, per-class, and confusion-matrix metrics.
- Joblib, predictions, split manifest, run metadata, input/artifact hashes.
- Configuration-based benchmark execution.
- Explicit study-region and missing-AOI configuration.

## Blocked

1. Exact approved AOI polygons for Punjab, Western Uttar Pradesh, Maharashtra, Karnataka, and Bihar.
2. Ground-truth labels supporting the exact six-class target across all five regions.
3. Compatible imagery with temporal and cloud/quality metadata.
4. Leakage-resistant regional/spatial-block train, validation, and test data.
5. Verified checkpoint-to-six-class segmentation adapters and adaptation strategy.
6. Foundation-model fine-tuning, inference, paired comparison, uncertainty, and dashboard integration.

## Exact statement

THE ORIGINAL SIX-CLASS, FIVE-REGION FOUNDATION-MODEL COMPARISON HAS NOT YET BEEN COMPLETED.
