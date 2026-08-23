from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Mapping


@dataclass(frozen=True)
class TaskBrief:
    task_id: str
    objective: str
    known_information: tuple[str, ...]
    unresolved_requirements: tuple[str, ...]
    exclusions: tuple[str, ...]
    temporal_anchor: str | None
    raw_question: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "TaskBrief":
        return cls(
            task_id=str(value["task_id"]),
            objective=str(value["objective"]),
            known_information=tuple(value.get("known_information", ())),
            unresolved_requirements=tuple(value.get("unresolved_requirements", ())),
            exclusions=tuple(value.get("exclusions", ())),
            temporal_anchor=value.get("temporal_anchor"),
            raw_question=str(value["raw_question"]),
        )


@dataclass(frozen=True)
class MemoryRelation:
    relation_type: str
    target_memory_id: str
    note: str = ""


@dataclass(frozen=True)
class MemoryBundle:
    memory_id: str
    title: str
    summary: str
    timestamp: str | None
    source_session_ids: tuple[str, ...]
    source_turn_ids: tuple[str, ...]
    source_texts: tuple[str, ...]
    retrieval_scores: Mapping[str, float] = field(default_factory=dict)
    usage_notes: tuple[str, ...] = ()
    relations: tuple[MemoryRelation, ...] = ()
    metadata: Mapping[str, Any] = field(default_factory=dict)
    experience_context: Mapping[str, str | int | float | bool | None] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "MemoryBundle":
        return cls(
            memory_id=str(value["memory_id"]),
            title=str(value["title"]),
            summary=str(value["summary"]),
            timestamp=value.get("timestamp"),
            source_session_ids=tuple(value.get("source_session_ids", ())),
            source_turn_ids=tuple(value.get("source_turn_ids", ())),
            source_texts=tuple(value.get("source_texts", ())),
            retrieval_scores={
                str(key): float(score)
                for key, score in value.get("retrieval_scores", {}).items()
            },
            usage_notes=tuple(value.get("usage_notes", ())),
            relations=tuple(
                MemoryRelation(**relation) for relation in value.get("relations", ())
            ),
            metadata=dict(value.get("metadata", {})),
            experience_context=dict(value.get("experience_context", {})),
        )


@dataclass(frozen=True)
class CandidatePool:
    task_id: str
    candidates: tuple[MemoryBundle, ...]
    candidate_k: int
    retrieval_policy: str
    source_commit: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "candidate_k": self.candidate_k,
            "retrieval_policy": self.retrieval_policy,
            "source_commit": self.source_commit,
            "candidates": [candidate.to_dict() for candidate in self.candidates],
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "CandidatePool":
        return cls(
            task_id=str(value["task_id"]),
            candidates=tuple(
                MemoryBundle.from_dict(candidate)
                for candidate in value.get("candidates", ())
            ),
            candidate_k=int(value["candidate_k"]),
            retrieval_policy=str(value["retrieval_policy"]),
            source_commit=str(value["source_commit"]),
        )


@dataclass(frozen=True)
class OnlineTask:
    task_id: str
    conversation_id: str
    question: str
    temporal_anchor: str | None
    sessions: tuple[Mapping[str, Any], ...]


@dataclass(frozen=True)
class ReaderResult:
    answer: str
    cited_memory_ids: tuple[str, ...]
    rationale: str
    raw_response: str
