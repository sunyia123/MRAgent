import numpy as np

from adapters.memory.mragent_backend import MRAgentMemoryBackend, UPSTREAM_COMMIT
from experience_control.core.models import MemoryRelation
from experience_control.storage.sidecar_store import SidecarStore
from memory.system import EpisodeEvent, MemorySystem


def test_backend_builds_traceable_event_bundle_and_merges_sidecar(tmp_path):
    memory = MemorySystem()
    memory.raw_text = {"D1": {"D1:1": "user:first source"}}
    memory.episode_events["D1:1-1"] = EpisodeEvent(
        "D1:1-1", "First fact.", "D1:1", np.array([1.0, 0.0]), time="2023-03-20"
    )
    memory.episode_events["D1:1-2"] = EpisodeEvent(
        "D1:1-2", "Second fact.", "D1:1", np.array([0.9, 0.1]), time="2023-03-20"
    )
    sidecar = SidecarStore(tmp_path)
    sidecar.append(
        "M-D1:1",
        usage_notes=("Use together",),
        priority_delta=1,
        relations=(MemoryRelation("combine_with", "M-D2:1"),),
    )

    backend = MRAgentMemoryBackend(memory, sidecar)
    bundle = backend.build_bundle("D1:1-2", {"fusion": 7.0})
    pool = backend.build_candidate_pool("q1", [("D1:1-1", {"fusion": 7.0})], 12)

    assert bundle.memory_id == "M-D1:1"
    assert bundle.source_turn_ids == ("D1:1",)
    assert bundle.source_texts == ("user:first source",)
    assert bundle.metadata["event_ids"] == ("D1:1-1", "D1:1-2")
    assert bundle.usage_notes == ("Use together",)
    assert pool.source_commit == UPSTREAM_COMMIT
    assert pool.candidates[0].to_dict().keys() == bundle.to_dict().keys()
