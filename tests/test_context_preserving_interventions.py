from experience_control.audit.context_preserving_intervention_validator import (
    ContextPreservingInterventionValidator,
)
from experience_control.core import CandidatePool, ContextState, MemoryBundle
from experience_control.core.usage_rules import (
    RelationAttribution,
    SetContributionReview,
)


def _bundle(memory_id):
    return MemoryBundle(
        memory_id, memory_id, memory_id, None, ("D1",), ("D1:1",), (memory_id,)
    )


def _context():
    return ContextState(
        "q1", "longmemeval", "en-US", None, "recall", (), {}, {}, {}, "v1"
    )


def _relation(relation_type, validation):
    return RelationAttribution(
        ("M1", "M2"),
        relation_type,
        "likely_supported",
        "high",
        "claim",
        (),
        validation,
    )


def test_relation_leave_one_out_keeps_nonparticipant_background():
    pool = CandidatePool(
        "q1", tuple(_bundle(value) for value in ("B", "M1", "M2")), 3, "fixed", "c"
    )
    review = SetContributionReview((), (_relation("complementary", "combination"),), (), "")
    plans = ContextPreservingInterventionValidator().build_plans(
        "q1", pool, ("B", "M1", "M2"), review
    )
    plan = plans[0]
    assert [variant.active_memory_ids for variant in plan.variants] == [
        ("B", "M2"),
        ("B", "M1"),
    ]


def test_replacement_keeps_background_and_swaps_only_relation_members():
    attribution = _relation("replacement", "replacement")
    variants = ContextPreservingInterventionValidator._relation_variants(
        attribution, ("B", "M1", "M2"), attribution.participant_memory_ids
    )
    assert [variant.active_memory_ids for variant in variants] == [
        ("B", "M1"),
        ("B", "M2"),
    ]


def test_complementary_claim_uses_full_set_vs_all_leave_one_out_variants():
    pool = CandidatePool(
        "q1", tuple(_bundle(value) for value in ("B", "M1", "M2")), 3, "fixed", "c"
    )
    review = SetContributionReview((), (_relation("complementary", "combination"),), (), "")
    validator = ContextPreservingInterventionValidator()
    plan = validator.build_plans("q1", pool, ("B", "M1", "M2"), review)[0]
    evidence = validator.assess(
        plan,
        task_id="q1",
        context=_context(),
        baseline_metrics={"judge": 1.0, "f1": 1.0, "evidence_hit": 1.0},
        variant_metrics={
            "without:M1": {"judge": 0.0, "f1": 0.2, "evidence_hit": 0.5},
            "without:M2": {"judge": 0.0, "f1": 0.3, "evidence_hit": 0.5},
        },
        reader_cache_keys=("r1", "r2"),
        judge_cache_keys=("j1", "j2"),
    )
    assert evidence.verdict == "supported"
    assert evidence.context_state["task_id"] == "q1"


def test_wrong_full_set_makes_complementarity_inconclusive():
    pool = CandidatePool(
        "q1", tuple(_bundle(value) for value in ("B", "M1", "M2")), 3, "fixed", "c"
    )
    review = SetContributionReview((), (_relation("complementary", "combination"),), (), "")
    validator = ContextPreservingInterventionValidator()
    plan = validator.build_plans("q1", pool, ("B", "M1", "M2"), review)[0]
    evidence = validator.assess(
        plan,
        task_id="q1",
        context=_context(),
        baseline_metrics={"judge": 0.0, "f1": 0.2},
        variant_metrics={
            "without:M1": {"judge": 0.0, "f1": 0.1},
            "without:M2": {"judge": 0.0, "f1": 0.3},
        },
        reader_cache_keys=("r1", "r2"),
        judge_cache_keys=("j1", "j2"),
    )
    assert evidence.verdict == "inconclusive"
