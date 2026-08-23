from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Literal, Sequence


CONTRIBUTION_LABELS = ("有帮助", "无明显作用", "造成误导")
DEFAULT_F1_TOLERANCE = 0.02
DeleteContributionLabel = Literal["helpful", "no clear effect", "misleading"]
ValidationVerdict = Literal["supported", "contradicted", "inconclusive"]


@dataclass(frozen=True)
class DeleteEffectAssessment:
    verdict: ValidationVerdict
    label: DeleteContributionLabel | None
    rationale: str
    judge_before: bool
    judge_after: bool
    f1_before: float
    f1_after: float
    f1_delta: float


def assess_delete_effect(
    *,
    baseline_correct: bool,
    baseline_f1: float,
    deletion_correct: bool,
    deletion_f1: float,
    tolerance: float = DEFAULT_F1_TOLERANCE,
) -> DeleteEffectAssessment:
    if tolerance < 0:
        raise ValueError("F1 tolerance must be non-negative")
    delta = deletion_f1 - baseline_f1
    if baseline_correct and not deletion_correct:
        if delta > tolerance:
            verdict, label, rationale = (
                "inconclusive",
                None,
                "Judge changed from correct to wrong while F1 materially increased.",
            )
        else:
            verdict, label, rationale = (
                "supported",
                "helpful",
                "Deleting the member changed the task from correct to wrong.",
            )
    elif not baseline_correct and deletion_correct:
        if delta < -tolerance:
            verdict, label, rationale = (
                "inconclusive",
                None,
                "Judge changed from wrong to correct while F1 materially decreased.",
            )
        else:
            verdict, label, rationale = (
                "supported",
                "misleading",
                "Deleting the member changed the task from wrong to correct.",
            )
    elif abs(delta) <= tolerance:
        verdict, label, rationale = (
            "supported",
            "no clear effect",
            "Judge was unchanged and the F1 change stayed within the fixed tolerance.",
        )
    else:
        verdict, label, rationale = (
            "inconclusive",
            None,
            (
                "Judge did not provide a decisive label and the F1 change was material or "
                "both answers remained correct."
            ),
        )
    return DeleteEffectAssessment(
        verdict,
        label,
        rationale,
        baseline_correct,
        deletion_correct,
        float(baseline_f1),
        float(deletion_f1),
        float(delta),
    )


@dataclass(frozen=True)
class ContributionAgreement:
    item_count: int
    accuracy: float
    majority_baseline_accuracy: float
    uniform_random_expected_accuracy: float
    beats_majority: bool
    beats_uniform_random: bool


def derive_delete_label(
    full_score: float, without_score: float, *, tolerance: float = 0.0
) -> str:
    difference = full_score - without_score
    if difference > tolerance:
        return "有帮助"
    if difference < -tolerance:
        return "造成误导"
    return "无明显作用"


def pair_is_complementary(
    score_a: float, score_b: float, score_pair: float, *, tolerance: float = 0.0
) -> bool:
    return score_pair > max(score_a, score_b) + tolerance


def contribution_agreement(
    predicted_labels: Sequence[str], derived_labels: Sequence[str]
) -> ContributionAgreement:
    if len(predicted_labels) != len(derived_labels) or not derived_labels:
        raise ValueError("predicted and derived labels must have the same positive length")
    invalid = (set(predicted_labels) | set(derived_labels)).difference(
        CONTRIBUTION_LABELS
    )
    if invalid:
        raise ValueError(f"unsupported contribution labels: {sorted(invalid)}")
    item_count = len(derived_labels)
    accuracy = sum(
        predicted == derived
        for predicted, derived in zip(predicted_labels, derived_labels)
    ) / item_count
    majority_accuracy = max(Counter(derived_labels).values()) / item_count
    random_accuracy = 1.0 / len(CONTRIBUTION_LABELS)
    return ContributionAgreement(
        item_count=item_count,
        accuracy=accuracy,
        majority_baseline_accuracy=majority_accuracy,
        uniform_random_expected_accuracy=random_accuracy,
        beats_majority=accuracy > majority_accuracy,
        beats_uniform_random=accuracy > random_accuracy,
    )
