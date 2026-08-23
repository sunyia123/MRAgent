import json

from experience_control.core.models import CandidatePool, MemoryBundle
from experiments.run_set_contribution_validation import (
    build_intervention_plan,
    freeze_audit_manifest,
)


def _bundle(index):
    return MemoryBundle(
        f"M{index}",
        f"memory {index}",
        f"fact {index}",
        None,
        ("D1",),
        (f"D1:{index}",),
        (f"fact {index}",),
    )


def test_freeze_contribution_manifest_is_stratified_and_immutable(tmp_path):
    ids = [f"q{index}" for index in range(440)]
    manifest = {
        "dataset": "LongMemEval",
        "split": "main_test",
        "status": "frozen_unseen",
        "freeze_boundary": {"unseen_main_test": True},
        "ids": ids,
    }
    evaluation = {
        task_id: {"question_type": "type-a" if index < 220 else "type-b"}
        for index, task_id in enumerate(ids)
    }
    path = tmp_path / "audit.json"

    freeze_audit_manifest(
        test_manifest=manifest, evaluation=evaluation, output_path=path
    )
    first = path.read_text(encoding="utf-8")
    freeze_audit_manifest(
        test_manifest=manifest, evaluation=evaluation, output_path=path
    )
    value = json.loads(first)

    assert value["count"] == 120
    assert value["selection"]["quotas"] == {"type-a": 60, "type-b": 60}
    assert path.read_text(encoding="utf-8") == first


def test_intervention_plan_uses_l5_set_and_declared_relation():
    pool = CandidatePool(
        "q1", tuple(_bundle(index) for index in range(1, 6)), 5, "rrf", "raw"
    )
    relation = {
        "left_memory_id": "M1",
        "right_memory_id": "M3",
        "relation_type": "互补",
        "reason": "joint fact",
    }
    row = {
        "candidate_pool": pool.to_dict(),
        "methods": {
            "L4": {"selection_trace": {"relations": [relation]}},
            "L5": {
                "selected_memory_ids": ["M1", "M2"],
                "selection_trace": {"relations": [relation]},
            },
        },
    }
    review = {"items": [], "relations": []}

    plans = build_intervention_plan(row, review)
    by_condition = {plan["condition"]: plan for plan in plans}

    assert by_condition["full"]["active_memory_ids"] == ["M1", "M2"]
    assert by_condition["delete:M1"]["active_memory_ids"] == ["M2"]
    assert by_condition["add:M3"]["active_memory_ids"] == ["M1", "M2", "M3"]
    assert by_condition["pair:M1+M3:A+B"]["active_memory_ids"] == ["M1", "M3"]
