from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Sequence


CONTRIBUTION_LABELS = ("有帮助", "无明显作用", "造成误导")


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
