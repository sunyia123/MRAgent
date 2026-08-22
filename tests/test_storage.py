import pytest

from experience_control.core.models import CandidatePool, MemoryBundle, MemoryRelation
from experience_control.storage.candidate_pool_store import CandidatePoolStore
from experience_control.storage.sidecar_store import SidecarStore


def _pool(summary: str = "summary") -> CandidatePool:
    bundle = MemoryBundle(
        memory_id="M-D1:1",
        title="event",
        summary=summary,
        timestamp=None,
        source_session_ids=("D1",),
        source_turn_ids=("D1:1",),
        source_texts=("source",),
    )
    return CandidatePool("q1", (bundle,), 12, "fixed-v1", "abc")


def test_candidate_pool_freeze_is_replayable_and_immutable(tmp_path):
    store = CandidatePoolStore()
    path = tmp_path / "q1.json"
    store.freeze(path, _pool())
    store.freeze(path, _pool())
    assert store.load(path) == _pool()
    with pytest.raises(FileExistsError):
        store.freeze(path, _pool("changed"))


def test_sidecar_versions_usage_and_relations_without_touching_facts(tmp_path):
    store = SidecarStore(tmp_path)
    first = store.append(
        "M-D1:1",
        usage_notes=("Use for completed visits",),
        priority_delta=1,
        relations=(MemoryRelation("combine_with", "M-D2:1", "same month"),),
        provenance={"run_id": "r1"},
    )
    second = store.append(
        "M-D1:1",
        usage_notes=("Exclude future plans",),
        priority_delta=0,
        provenance={"run_id": "r2"},
    )

    assert first.version == 1
    assert first.relations[0].target_memory_id == "M-D2:1"
    assert second.version == 2
    assert second.usage_notes == ("Exclude future plans",)
    assert second.relations == ()
    assert len(store.versions_path.read_text(encoding="utf-8").splitlines()) == 2
