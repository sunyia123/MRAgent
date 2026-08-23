from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Mapping, Sequence

from experience_control.core.models import MemoryBundle


_MEMORY_HEADING = re.compile(r"^## Candidate experience (\S+)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class VisibleEvidenceAudit:
    evidence_level: str
    reference_ids: tuple[str, ...]
    parent_evidence_ids: tuple[str, ...]
    visible_evidence_ids: tuple[str, ...]
    cited_evidence_ids: tuple[str, ...]
    parent_recall: float | None
    visible_recall: float | None
    citation_recall: float | None
    prompt_memory_ids: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def prompt_memory_ids(prompt: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(_MEMORY_HEADING.findall(prompt)))


def _sources(bundle: MemoryBundle, evidence_level: str) -> tuple[str, ...]:
    return (
        bundle.source_turn_ids
        if evidence_level == "turn"
        else bundle.source_session_ids
    )


def _evidence_ids(
    bundles: Sequence[MemoryBundle],
    memory_ids: Sequence[str],
    reference_ids: Sequence[str],
    evidence_level: str,
) -> tuple[str, ...]:
    wanted = set(memory_ids)
    reference = set(reference_ids)
    found = {
        source
        for bundle in bundles
        if bundle.memory_id in wanted
        for source in _sources(bundle, evidence_level)
        if source in reference
    }
    return tuple(source for source in reference_ids if source in found)


def _recall(found: Sequence[str], reference: Sequence[str]) -> float | None:
    return None if not reference else len(set(found)) / len(set(reference))


def audit_visible_evidence(
    *,
    bundles: Sequence[MemoryBundle],
    selected_memory_ids: Sequence[str],
    reader_prompt: str,
    cited_memory_ids: Sequence[str],
    reference_turn_ids: Sequence[str],
    reference_session_ids: Sequence[str],
) -> VisibleEvidenceAudit:
    evidence_level = "turn" if reference_turn_ids else "session"
    reference_ids = tuple(
        dict.fromkeys(reference_turn_ids or reference_session_ids)
    )
    visible_ids = prompt_memory_ids(reader_prompt)
    parent = _evidence_ids(
        bundles,
        selected_memory_ids,
        reference_ids,
        evidence_level,
    )
    visible = _evidence_ids(
        bundles,
        visible_ids,
        reference_ids,
        evidence_level,
    )
    cited = _evidence_ids(
        bundles,
        cited_memory_ids,
        reference_ids,
        evidence_level,
    )
    return VisibleEvidenceAudit(
        evidence_level=evidence_level,
        reference_ids=reference_ids,
        parent_evidence_ids=parent,
        visible_evidence_ids=visible,
        cited_evidence_ids=cited,
        parent_recall=_recall(parent, reference_ids),
        visible_recall=_recall(visible, reference_ids),
        citation_recall=_recall(cited, reference_ids),
        prompt_memory_ids=visible_ids,
    )


def audit_from_payload(
    *,
    candidate_pool: Mapping[str, object],
    method: Mapping[str, object],
    reader_prompt: str,
    reference_turn_ids: Sequence[str],
    reference_session_ids: Sequence[str],
) -> VisibleEvidenceAudit:
    bundles = tuple(
        MemoryBundle.from_dict(value)
        for value in candidate_pool.get("candidates", ())
    )
    reader = method.get("reader", {})
    if not isinstance(reader, Mapping):
        raise ValueError("method reader payload must be a mapping")
    return audit_visible_evidence(
        bundles=bundles,
        selected_memory_ids=tuple(method.get("selected_memory_ids", ())),
        reader_prompt=reader_prompt,
        cited_memory_ids=tuple(reader.get("cited_memory_ids", ())),
        reference_turn_ids=reference_turn_ids,
        reference_session_ids=reference_session_ids,
    )
