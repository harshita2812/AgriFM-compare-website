# Spatial Split Verification

**Status:** PARTIALLY VERIFIED / ORIGINAL EXPERIMENT BLOCKED

## Current 13-class baseline

The implemented baseline uses a deterministic global field-ID holdout:

- Seed 42.
- Fields are sampled once for test assignment.
- Train/test field-ID overlap is zero.
- Adjacent-field/spatial dependence is not represented by a geographic buffer.
- This is field-level holdout, not geographic regional generalization or a spatial-block holdout.

The three-tile smoke split and the independent recalculation verify no field-ID overlap.

## Original experiment

No approved AOIs or compatible ground-truth imagery exist for the five-region six-class target. Therefore no valid original train/validation/test spatial split can be generated.

Chip overlap detection, spatial buffers, temporal separation, and block-distribution visualization remain blocked on the real original task data.
