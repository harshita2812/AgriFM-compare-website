# Foundation Model Readiness

**Status:** BLOCKED

| Model | Checkpoint | Adapter | Current status |
|---|---|---|---|
| Prithvi-EO-2.0-300M | Locked and hash-verified | Not implemented | BLOCKED: target-specific segmentation head, six-class mapping, and compatible input coverage unavailable |
| SatMAE | Locked and hash-verified | Not implemented | BLOCKED: target-specific segmentation head and compatible inputs unavailable |
| CROMA | Locked and hash-verified | Not implemented | BLOCKED: requires paired Sentinel-1/2; target head unavailable |
| ResNet-50 | Locked and hash-verified | Not implemented | BLOCKED: target-specific adaptation and compatible segmentation labels unavailable |

Checkpoint presence proves bytes and source hash only. It does not prove operational crop-segmentation performance.

No foundation-model adapter is registered. No random, dummy, or checkpoint-free predictions are accepted as real model execution.
