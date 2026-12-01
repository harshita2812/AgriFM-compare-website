"""Explicit model-adapter contract; unsupported model/task pairs fail closed."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


class ModelAdapter(Protocol):
    model_id: str
    task: str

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
        "input_bands": list(value.input_bands), "output_class_ids": list(value.output_class_ids)}
        for value in sorted(_REGISTRY.values(), key=lambda entry: (entry.model_id, entry.task))]
