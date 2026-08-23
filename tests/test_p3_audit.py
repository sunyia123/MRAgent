from experience_control.audit.derived_labels import (
    assess_delete_effect,
    contribution_agreement,
    derive_delete_label,
    pair_is_complementary,
)
from experience_control.audit.intervention_runner import InterventionRunner
from experience_control.core.models import CandidatePool, MemoryBundle, ReaderResult, TaskBrief


def _bundle(memory_id):
    return MemoryBundle(memory_id, memory_id, memory_id, None, ("D1",), ("D1:1",), (memory_id,))


class Reader:
    def answer(self, task, bundles):
        answer = "+".join(bundle.memory_id for bundle in bundles)
        return ReaderResult(answer, tuple(bundle.memory_id for bundle in bundles), "", answer)


def test_intervention_runner_replays_full_delete_add_and_pair_conditions():
    pool = CandidatePool(
        "q1", (_bundle("M1"), _bundle("M2"), _bundle("M3")), 3, "fixed", "commit"
    )
    task = TaskBrief("q1", "x", (), (), (), None, "question")
    runner = InterventionRunner(
        Reader(),
        f1_scorer=lambda prediction, reference: float(prediction == reference),
        judge_scorer=lambda question, reference, prediction: float(reference in prediction),
    )
    results = runner.run(
        task,
        pool,
        ("M1", "M2"),
        reference_answer="M1+M2",
        addition_memory_ids=("M3",),
        pair_memory_ids=("M1", "M2"),
        repeats=3,
    )

    conditions = {result.condition for result in results}
    assert conditions == {
        "full",
        "delete:M1",
        "delete:M2",
        "add:M3",
        "pair:M1",
        "pair:M2",
        "pair:M1+M2",
    }
    assert len(results) == 21
    assert all(result.active_memory_ids for result in results if result.condition != "delete:M1")


def test_derived_audit_labels_and_pair_complementarity():
    assert derive_delete_label(1.0, 0.0) == "有帮助"
    assert derive_delete_label(0.0, 1.0) == "造成误导"
    assert derive_delete_label(1.0, 1.0) == "无明显作用"
    assert pair_is_complementary(0.0, 0.0, 1.0)
    assert not pair_is_complementary(1.0, 0.0, 1.0)


def test_revised_delete_effect_uses_judge_flips_and_tri_state_coverage():
    helpful = assess_delete_effect(
        baseline_correct=True,
        baseline_f1=1.0,
        deletion_correct=False,
        deletion_f1=0.4,
    )
    misleading = assess_delete_effect(
        baseline_correct=False,
        baseline_f1=0.1,
        deletion_correct=True,
        deletion_f1=0.8,
    )
    no_effect = assess_delete_effect(
        baseline_correct=False,
        baseline_f1=0.20,
        deletion_correct=False,
        deletion_f1=0.21,
    )
    uncertain = assess_delete_effect(
        baseline_correct=False,
        baseline_f1=0.20,
        deletion_correct=False,
        deletion_f1=0.40,
    )
    both_correct_no_effect = assess_delete_effect(
        baseline_correct=True,
        baseline_f1=0.90,
        deletion_correct=True,
        deletion_f1=0.91,
    )
    conflicting_flip = assess_delete_effect(
        baseline_correct=True,
        baseline_f1=0.20,
        deletion_correct=False,
        deletion_f1=0.80,
    )

    assert (helpful.verdict, helpful.label) == ("supported", "helpful")
    assert (misleading.verdict, misleading.label) == ("supported", "misleading")
    assert (no_effect.verdict, no_effect.label) == ("supported", "no clear effect")
    assert (uncertain.verdict, uncertain.label) == ("inconclusive", None)
    assert (both_correct_no_effect.verdict, both_correct_no_effect.label) == (
        "supported",
        "no clear effect",
    )
    assert (conflicting_flip.verdict, conflicting_flip.label) == (
        "inconclusive",
        None,
    )


def test_contribution_agreement_compares_with_majority_and_random_baselines():
    summary = contribution_agreement(
        ("有帮助", "无明显作用", "造成误导", "有帮助"),
        ("有帮助", "无明显作用", "造成误导", "无明显作用"),
    )

    assert summary.item_count == 4
    assert summary.accuracy == 0.75
    assert summary.majority_baseline_accuracy == 0.5
    assert summary.beats_majority is True
    assert summary.beats_uniform_random is True
