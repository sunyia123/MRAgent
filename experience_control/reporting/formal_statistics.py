from __future__ import annotations

import random
from collections import defaultdict
from statistics import mean
from typing import Hashable, Sequence


def paired_bootstrap_interval(
    left: Sequence[float],
    right: Sequence[float],
    *,
    clusters: Sequence[Hashable] | None = None,
    samples: int = 10_000,
    seed: int = 20260822,
    confidence: float = 0.95,
) -> dict[str, float | int]:
    """Percentile interval for the paired mean difference left - right."""

    if len(left) != len(right) or not left:
        raise ValueError("paired bootstrap requires equally sized non-empty inputs")
    if samples <= 0 or not 0 < confidence < 1:
        raise ValueError("bootstrap samples and confidence are invalid")
    differences = [float(a) - float(b) for a, b in zip(left, right)]
    if clusters is None:
        groups = [[index] for index in range(len(differences))]
    else:
        if len(clusters) != len(differences):
            raise ValueError("cluster labels must align with paired values")
        grouped: dict[Hashable, list[int]] = defaultdict(list)
        for index, cluster in enumerate(clusters):
            grouped[cluster].append(index)
        groups = list(grouped.values())
    generator = random.Random(seed)
    bootstrapped = []
    for _ in range(samples):
        chosen = [generator.choice(groups) for _ in groups]
        bootstrapped.append(
            mean(differences[index] for group in chosen for index in group)
        )
    bootstrapped.sort()
    tail = (1 - confidence) / 2
    lower_index = min(samples - 1, max(0, int(tail * samples)))
    upper_index = min(samples - 1, max(0, int((1 - tail) * samples) - 1))
    return {
        "estimate": mean(differences),
        "lower": bootstrapped[lower_index],
        "upper": bootstrapped[upper_index],
        "confidence": confidence,
        "samples": samples,
        "seed": seed,
    }


def pareto_frontier(
    points: Sequence[tuple[str, float, float]],
) -> tuple[str, ...]:
    """Return non-dominated IDs where lower cost and higher score are better."""

    frontier = []
    for point_id, cost, score in points:
        dominated = any(
            other_cost <= cost
            and other_score >= score
            and (other_cost < cost or other_score > score)
            for other_id, other_cost, other_score in points
            if other_id != point_id
        )
        if not dominated:
            frontier.append((cost, -score, point_id))
    return tuple(point_id for _, _, point_id in sorted(frontier))


__all__ = ["paired_bootstrap_interval", "pareto_frontier"]
