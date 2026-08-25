from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Mapping


def _plain(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_plain(item) for item in value]
    if isinstance(value, list):
        return [_plain(item) for item in value]
    return value


@dataclass(frozen=True)
class TaskContext:
    task_id: str
    target_entity: str
    decision_time: str
    forecast_horizon: str
    task_goal: str
    market_state: Mapping[str, Any]
    visible_information_ids: tuple[str, ...]
    visible_information: tuple[Mapping[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return _plain(asdict(self))


@dataclass(frozen=True)
class ReflectionMemory:
    memory_id: str
    content: str
    derived_from: tuple[str, ...]
    applicability_condition: str
    created_at: str
    version_id: str

    def to_dict(self) -> dict[str, Any]:
        return _plain(asdict(self))


@dataclass(frozen=True)
class OutcomeObservation:
    outcome_id: str
    task_id: str
    observed_at: str
    matured: bool
    outcome_label: str
    task_score: Mapping[str, Any]
    source_ref: str

    def to_dict(self) -> dict[str, Any]:
        return _plain(asdict(self))


@dataclass(frozen=True)
class MemoryStateAssessment:
    task_id: str
    assessments: tuple[Mapping[str, Any], ...]
    selected_memory_ids: tuple[str, ...]
    set_sufficiency: str
    missing_information: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return _plain(asdict(self))


@dataclass(frozen=True)
class MemoryUpdateDecision:
    task_id: str
    target_memory_ids: tuple[str, ...]
    decisions: tuple[Mapping[str, Any], ...]
    needs_intervention: bool

    def to_dict(self) -> dict[str, Any]:
        return _plain(asdict(self))
