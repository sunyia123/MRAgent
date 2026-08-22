from __future__ import annotations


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
