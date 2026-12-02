"""Explicit model-adapter contract; unsupported model/task pairs fail closed."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import json
from typing import Any, Protocol


class ModelAdapter(Protocol):
    model_id: str
    task: str

    def load_checkpoint(self, checkpoint_path: Path) -> Any:
        """Load and validate a pinned checkpoint."""

    def validate_input(self, inputs: Any) -> dict[str, Any]:
        """Validate channels, shape, dtype, and missing values."""

    def preprocess(self, inputs: Any) -> Any:
        """Apply model-specific normalization and temporal reshaping."""

    def infer(self, inputs: Any) -> Any:
        """Run model inference."""

    def predict_probabilities(self, inputs: Any) -> Any:
        """Return finite probabilities aligned as batch, class, row, column."""

    def metadata(self) -> dict[str, Any]:
        """Return adaptation and provenance metadata."""

    def cleanup(self) -> None:
        """Release model and accelerator resources."""

    def predict(self, inputs: Any) -> Any:
        """Return predictions with the documented sample and class alignment."""


@dataclass(frozen=True)
class AdapterRegistration:
    model_id: str
    task: str
    adapter: ModelAdapter
    version: str
    input_bands: tuple[str, ...]
    output_class_ids: tuple[int, ...]
    checkpoint_status: str = "BLOCKED"
    license_status: str = "UNVERIFIED"
    expected_input_size: tuple[int, int] | None = None
    adaptation_strategy: str = "NOT_IMPLEMENTED"
    checkpoint_url: str | None = None
    checkpoint_revision: str | None = None
    checkpoint_sha256: str | None = None
    license: str | None = None
    license_url: str | None = None


_REGISTRY: dict[tuple[str, str], AdapterRegistration] = {}


class AdapterUnavailable(RuntimeError):
    pass


def register_adapter(registration: AdapterRegistration) -> None:
    if not registration.model_id.strip() or not registration.task.strip() or not registration.version.strip():
        raise ValueError("Adapter model ID, task, and version are required.")
    if not registration.input_bands or not registration.output_class_ids:
        raise ValueError("An adapter must declare input bands and output class IDs.")
    key = (registration.model_id, registration.task)
    if key in _REGISTRY:
        raise ValueError(f"An adapter is already registered for {key[0]} / {key[1]}.")
    _REGISTRY[key] = registration


def get_adapter(model_id: str, task: str) -> AdapterRegistration:
    try:
        return _REGISTRY[(model_id, task)]
    except KeyError as error:
        raise AdapterUnavailable(
            f"No verified inference adapter is registered for model '{model_id}' and task '{task}'."
        ) from error


def list_adapters() -> list[dict[str, Any]]:
    return [{"model_id": value.model_id, "task": value.task, "version": value.version,
        "input_bands": list(value.input_bands), "output_class_ids": list(value.output_class_ids),
        "checkpoint_status": value.checkpoint_status, "license_status": value.license_status,
        "expected_input_size": list(value.expected_input_size) if value.expected_input_size else None,
        "adaptation_strategy": value.adaptation_strategy}
        for value in sorted(_REGISTRY.values(), key=lambda entry: (entry.model_id, entry.task))]


_MODEL_INPUT_SPECS = {
    "prithvi-300m": {
        "input_bands": ["B02", "B03", "B04", "B05", "B06", "B07"],
        "expected_input_size": [224, 224],
        "temporal_frames": 4,
        "adaptation_strategy": "Frozen encoder plus new six-class segmentation head; target-specific training and HLS-compatible preprocessing required.",
    },
    "satmae-vit-base": {
        "input_bands": [
            "fMoW-Sentinel channel 1", "fMoW-Sentinel channel 2", "fMoW-Sentinel channel 3",
            "fMoW-Sentinel channel 4", "fMoW-Sentinel channel 5", "fMoW-Sentinel channel 6",
            "fMoW-Sentinel channel 7", "fMoW-Sentinel channel 8", "fMoW-Sentinel channel 11",
            "fMoW-Sentinel channel 12",
        ],
        "expected_input_size": [96, 96],
        "temporal_frames": None,
        "adaptation_strategy": "Frozen encoder plus new six-class segmentation head; source band indices and normalization must be reconciled before use.",
    },
    "croma-base": {
        "input_bands": [
            "Sentinel-1 channel 0", "Sentinel-1 channel 1",
            "B01", "B02", "B03", "B04", "B05", "B06",
            "B07", "B08", "B8A", "B09", "B11", "B12",
        ],
        "expected_input_size": [120, 120],
        "temporal_frames": None,
        "adaptation_strategy": "Frozen paired Sentinel-1/2 encoder plus new six-class segmentation head; paired, aligned SAR/optical inputs are required.",
    },
    "resnet50-a1-in1k": {
        "input_bands": ["RGB"],
        "expected_input_size": [224, 224],
        "temporal_frames": None,
        "adaptation_strategy": "Frozen ImageNet encoder plus new six-class segmentation head; conventional supervised baseline, not a geospatial foundation model.",
    },
}


# Checkpoints loaded by ml/pipeline/frozen_encoders.py for the AgriFieldNet 13-class probe only.
PROBE_LOADED_CHECKPOINTS = {"prithvi-300m", "resnet50-a1-in1k"}


def _pinned_model_records() -> list[dict[str, Any]]:
    lock_path = Path(__file__).resolve().parents[1] / "assets.lock.json"
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    assets = {item["id"]: item for item in lock.get("assets", []) if item.get("kind") == "checkpoint"}
    records = []
    for checkpoint_id, spec in _MODEL_INPUT_SPECS.items():
        asset = assets.get(checkpoint_id)
        if asset is None:
            records.append({
                "model_id": checkpoint_id.split("-")[0],
                "checkpoint_id": checkpoint_id,
                "checkpoint_status": "BLOCKED",
                "license_status": "UNVERIFIED",
                "status": "BLOCKED",
                "blocking_reasons": [f"No pinned checkpoint record exists in {lock_path.name}."],
                **spec,
            })
            continue
        checkpoint_pinned = (
            isinstance(asset.get("sha256"), str)
            and len(asset["sha256"]) == 64
            and isinstance(asset.get("revision"), str)
            and isinstance(asset.get("url"), str)
        )
        license_pinned = bool(asset.get("license") and asset.get("license_url"))
        records.append({
            "model_id": {
                "prithvi-300m": "prithvi",
                "satmae-vit-base": "satmae",
                "croma-base": "croma",
                "resnet50-a1-in1k": "resnet",
            }[checkpoint_id],
            "checkpoint_id": checkpoint_id,
            "checkpoint": asset.get("target"),
            "checkpoint_url": asset.get("url"),
            "checkpoint_revision": asset.get("revision"),
            "checkpoint_sha256": asset.get("sha256"),
            "checkpoint_size_bytes": asset.get("size_bytes"),
            "checkpoint_status": "PINNED_SHA256_NOT_RUNTIME_RECHECKED" if checkpoint_pinned else "UNVERIFIED",
            "license": asset.get("license"),
            "license_url": asset.get("license_url"),
            "license_status": "PINNED_SOURCE_REFERENCE" if license_pinned else "UNVERIFIED",
            "expected_input_size": spec["expected_input_size"],
            "expected_bands": spec["input_bands"],
            "input_bands": spec["input_bands"],
            "temporal_frames": spec["temporal_frames"],
            "adaptation_strategy": spec["adaptation_strategy"],
            "status": "BLOCKED",
            "blocking_reasons": [
                (
                    "Checkpoint loaded (runtime SHA-256, strict keys) only as a frozen encoder for the separate "
                    "AgriFieldNet 13-class linear probe (ml/pipeline/frozen_encoders.py); no six-class adapter, "
                    "segmentation head, or probability output is verified."
                    if checkpoint_id in PROBE_LOADED_CHECKPOINTS
                    else "No model-specific adapter has loaded this checkpoint and verified preprocessing or probability output."
                ),
                "No task-compatible labeled training set or validated six-class segmentation head is available.",
            ],
        })
    return records


PINNED_FOUNDATION_MODELS = _pinned_model_records()


def list_pinned_model_readiness() -> dict[str, Any]:
    return {
        "items": PINNED_FOUNDATION_MODELS,
        "count": len(PINNED_FOUNDATION_MODELS),
        "supported": False,
        "message": "Pinned checkpoint references do not establish an operational crop-segmentation inference system.",
    }
