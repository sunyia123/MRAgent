from experience_control.reporting.dev60_selection_analysis import summarize_dev60


def _method(correct: bool, recall: float) -> dict:
    return {
        "judge_correct": correct,
        "answer_f1": float(correct),
        "selected_items": 1,
        "selected_tokens": 10,
        "parent_evidence_recall": recall,
        "visible_evidence_recall": recall,
        "citation_recall": recall,
    }


def test_summary_assigns_one_failure_layer_per_task() -> None:
    methods = {
        name: _method(True, 1.0)
        for name in (
            "no_history",
            "hybrid_top1",
            "hybrid_top2",
            "token_matched_prefix",
            "hybrid_top4",
            "set_without_context",
            "set_with_context",
        )
    }
    rows = (
        {
            "task_id": "candidate",
            "question_type": "multi-session",
            "candidate_evidence_recall": 0.5,
            "methods": methods,
        },
        {
            "task_id": "reader",
            "question_type": "multi-session",
            "candidate_evidence_recall": 1.0,
            "methods": {**methods, "set_with_context": _method(False, 1.0)},
            "official_evidence_upper_bound": {
                "judge_correct": True,
                "answer_f1": 1.0,
            },
        },
    )

    summary = summarize_dev60(rows)

    assert summary["failure_layers"] == {
        "candidate_incomplete": 1,
        "reader_or_evaluation_failure": 1,
    }
    assert summary["official_evidence_upper_bound"]["recovered"] == 1
