import pytest

from experience_control.reporting.formal_statistics import (
    paired_bootstrap_interval,
    pareto_frontier,
)


def test_paired_bootstrap_is_deterministic_and_uses_left_minus_right():
    first = paired_bootstrap_interval(
        (1, 1, 0, 1), (0, 1, 0, 0), samples=500, seed=7
    )
    second = paired_bootstrap_interval(
        (1, 1, 0, 1), (0, 1, 0, 0), samples=500, seed=7
    )
    assert first == second
    assert first["estimate"] == 0.5
    assert first["lower"] <= first["estimate"] <= first["upper"]


def test_cluster_bootstrap_resamples_whole_conversations():
    result = paired_bootstrap_interval(
        (1, 1, 0, 0),
        (0, 0, 1, 1),
        clusters=("conv-a", "conv-a", "conv-b", "conv-b"),
        samples=200,
        seed=3,
    )
    assert result["estimate"] == 0.0
    assert result["lower"] == -1.0
    assert result["upper"] == 1.0


def test_paired_bootstrap_rejects_misaligned_clusters():
    with pytest.raises(ValueError, match="cluster labels"):
        paired_bootstrap_interval((1, 0), (0, 0), clusters=("conv",))


def test_pareto_frontier_excludes_more_expensive_lower_quality_points():
    assert pareto_frontier(
        (
            ("cheap", 100.0, 0.6),
            ("balanced", 200.0, 0.8),
            ("dominated", 250.0, 0.7),
            ("accurate", 300.0, 0.9),
        )
    ) == ("cheap", "balanced", "accurate")
