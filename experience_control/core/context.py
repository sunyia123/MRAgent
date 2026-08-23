from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Literal, Mapping, TypeAlias


Scalar: TypeAlias = str | int | float | bool | None
ExperienceContext: TypeAlias = Mapping[str, Scalar]
Locale: TypeAlias = Literal["zh-CN", "en-US"]


def _canonical_mapping(value: Mapping[str, Scalar]) -> dict[str, Scalar]:
    return {str(key): value[key] for key in sorted(value, key=str)}


@dataclass(frozen=True)
class ContextState:
    task_id: str
    domain: str
    language: Locale
    temporal_anchor: str | None
    task_intent: str
    target_entities: tuple[str, ...]
    constraints: Mapping[str, Scalar]
    environment_features: Mapping[str, Scalar]
    agent_features: Mapping[str, Scalar]
    context_version: str

    def __post_init__(self) -> None:
        if not self.task_id or not self.domain or not self.context_version:
            raise ValueError("context identifiers must be non-empty")
        if self.language not in {"zh-CN", "en-US"}:
            raise ValueError("context language must be zh-CN or en-US")
        if len(set(self.target_entities)) != len(self.target_entities):
            raise ValueError("target_entities must be unique")

    def canonical_dict(self) -> dict[str, object]:
        return {
            "task_id": self.task_id,
            "domain": self.domain,
            "language": self.language,
            "temporal_anchor": self.temporal_anchor,
            "task_intent": self.task_intent,
            "target_entities": list(self.target_entities),
            "constraints": _canonical_mapping(self.constraints),
            "environment_features": _canonical_mapping(
                self.environment_features
            ),
            "agent_features": _canonical_mapping(self.agent_features),
            "context_version": self.context_version,
        }

    def context_hash(self) -> str:
        payload = json.dumps(
            self.canonical_dict(),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def field_value(self, field: str) -> Scalar:
        if field == "domain":
            return self.domain
        if field == "language":
            return self.language
        if field == "temporal_anchor":
            return self.temporal_anchor
        if field == "task_intent":
            return self.task_intent
        prefixes = {
            "constraints.": self.constraints,
            "environment.": self.environment_features,
            "agent.": self.agent_features,
        }
        for prefix, values in prefixes.items():
            if field.startswith(prefix):
                return values.get(field[len(prefix) :])
        return None


__all__ = [
    "ContextState",
    "ExperienceContext",
    "Locale",
    "Scalar",
]
