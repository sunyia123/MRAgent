from experience_control.core.models import MemoryBundle
from experience_control.evaluation.visible_evidence_audit import (
    audit_visible_evidence,
    prompt_memory_ids,
)


def _bundle(memory_id: str, turn: str, session: str) -> MemoryBundle:
    return MemoryBundle(
        memory_id=memory_id,
        title=memory_id,
        summary=memory_id,
        timestamp=None,
        source_session_ids=(session,),
        source_turn_ids=(turn,),
        source_texts=(memory_id,),
    )


def test_visible_audit_distinguishes_selected_rendered_and_cited_evidence() -> None:
    bundles = (_bundle("M1", "D1:1", "D1"), _bundle("M2", "D2:1", "D2"))
    prompt = "## Candidate experience M1\n\ntext"

    result = audit_visible_evidence(
        bundles=bundles,
        selected_memory_ids=("M1", "M2"),
        reader_prompt=prompt,
        cited_memory_ids=("M1",),
        reference_turn_ids=("D1:1", "D2:1"),
        reference_session_ids=("D1", "D2"),
    )

    assert result.parent_recall == 1.0
    assert result.visible_recall == 0.5
    assert result.citation_recall == 0.5
    assert result.prompt_memory_ids == ("M1",)


def test_visible_audit_falls_back_to_session_evidence() -> None:
    bundles = (_bundle("M1", "D1:1", "D1"),)
    prompt = "## Candidate experience M1\n\ntext"

    result = audit_visible_evidence(
        bundles=bundles,
        selected_memory_ids=("M1",),
        reader_prompt=prompt,
        cited_memory_ids=("M1",),
        reference_turn_ids=(),
        reference_session_ids=("D1",),
    )

    assert result.evidence_level == "session"
    assert result.visible_recall == 1.0
    assert prompt_memory_ids(prompt) == ("M1",)
