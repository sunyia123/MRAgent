from experiments.analyze_selection_failure_decomposition import analyze


def _row(
    task_id: str,
    *,
    references: tuple[str, ...],
    candidate_sources: tuple[tuple[str, ...], ...],
    top4: tuple[str, ...],
    without: tuple[str, ...],
    with_context: tuple[str, ...],
    correct: tuple[bool, bool, bool],
) -> dict:
    candidates = [
        {
            "memory_id": f"M{index}",
            "source_turn_ids": list(sources),
            "source_session_ids": [f"S{index}"],
        }
        for index, sources in enumerate(candidate_sources, start=1)
    ]

    def method(selected: tuple[str, ...], judge_correct: bool) -> dict:
        return {
            "selected_memory_ids": list(selected),
            "metrics": {"judge_correct": judge_correct},
        }

    return {
        "task_id": task_id,
        "candidate_diagnostic": {
            "question_type": "synthetic",
            "reference_turn_ids": list(references),
            "reference_session_ids": ["S1"],
        },
        "candidate_pool": {"candidates": candidates},
        "methods": {
            "hybrid_top4": method(top4, correct[0]),
            "set_without_context": method(without, correct[1]),
            "set_with_context": method(with_context, correct[2]),
        },
    }


def test_decomposition_counts_evidence_deletion_and_reader_failure() -> None:
    rows = (
        _row(
            "overcompress",
            references=("T1", "T2"),
            candidate_sources=(("T1",), ("T2",), (), ()),
            top4=("M1", "M2", "M3", "M4"),
            without=("M1",),
            with_context=("M1", "M2"),
            correct=(True, False, True),
        ),
        _row(
            "reader_failure",
            references=("T1",),
            candidate_sources=(("T1",), (), (), ()),
            top4=("M1", "M2", "M3", "M4"),
            without=("M1",),
            with_context=("M1",),
            correct=(False, False, False),
        ),
        _row(
            "recall_failure",
            references=("T1", "T2"),
            candidate_sources=(("T1",), (), (), ()),
            top4=("M1", "M2", "M3", "M4"),
            without=("M1",),
            with_context=("M1",),
            correct=(False, False, False),
        ),
    )

    result = analyze(rows)
    without = result["selectors"]["set_without_context"]
    with_context = result["selectors"]["set_with_context"]

    assert without["primary_counts"]["过度压缩"] == 1
    assert without["primary_counts"]["选择充分但 Reader 失败"] == 1
    assert without["primary_counts"]["召回失败"] == 1
    assert without["deleted_evidence_count"] == 1
    assert with_context["primary_counts"]["成功压缩"] == 1
    assert result["coverage"]["official"]["hybrid_top4"]["mean_recall"] == 5 / 6
