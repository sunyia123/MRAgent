import json

import pytest

from experience_control.reporting.longmemeval_scientific import write_report
from experiments.freeze_longmemeval_config import freeze_configuration


def _method(correct):
    return {
        "selected_memory_ids": ["M1"],
        "selected_token_count": 10,
        "selection_trace": {
            "replacements": [],
            "extra_trace": {"triggered": False},
            "extra_model_call_count": 0,
        },
        "reader": {"answer": "a"},
        "judge": {"correct": correct},
        "metrics": {
            "answer_f1": float(correct),
            "session_evidence_recall": 1.0,
            "turn_evidence_recall": 1.0,
        },
    }


def _row(task_id="q1"):
    methods = {name: _method(name in {"L4", "L5", "L7"}) for name in ("L0", "L1", "L3", "L4", "L5", "L6", "L7")}
    methods["L3"]["selected_memory_ids"] = []
    return {
        "status": "complete",
        "task_id": task_id,
        "git_commit": "abc",
        "config_hash": "hash",
        "config": {
            "config": __import__(
                "experiments.run_longmemeval_nested", fromlist=["NestedExperimentConfig"]
            ).NestedExperimentConfig().to_dict(),
            "prompt_versions": {"reader": "v1"},
            "manifest_hash": "manifest",
        },
        "methods": methods,
        "candidate_diagnostic": {
            "candidate_hit_at_12": True,
            "candidate_evidence_recall": 1.0,
            "candidate_official_evidence_upper_bound_correct": True,
            "question_type": "temporal-reasoning",
        },
        "api_usage": [
            {
                "role": "reader",
                "request_count": 1,
                "prompt_tokens": 10,
                "completion_tokens": 2,
                "retries": 0,
                "latency_seconds": 0.5,
            }
        ],
    }


def test_scientific_report_contains_only_result_cost_and_mechanism_tables(tmp_path):
    root = tmp_path / "dev60"
    root.mkdir()
    (root / "results.jsonl").write_text(json.dumps(_row()) + "\n", encoding="utf-8")

    report = write_report(
        output_roots=(("development", root, 60),),
        report_path=tmp_path / "report.md",
    ).read_text(encoding="utf-8")

    assert "累计完成：1/60" in report
    assert "L3/L4 最终集合变化率" in report
    assert "Pair 触发率" in report
    assert "Candidate Hit@12" in report
    assert "API 成本与延迟" in report
    assert "PENDING" not in report
    assert "gate" not in report.casefold()


def test_freeze_requires_complete_ordered_single_commit_results(tmp_path):
    root = tmp_path / "abc" / "dev60"
    root.mkdir(parents=True)
    rows = [_row("q1"), _row("q2")]
    (root / "results.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )
    manifest = {"ids": ["q1", "q2"]}

    path = freeze_configuration(
        manifest=manifest, commit="abc", development_root=root
    )
    assert json.loads(path.read_text(encoding="utf-8"))["status"] == "frozen_after_complete_dev60"

    bad = rows[1] | {"git_commit": "other"}
    (root / "results.jsonl").write_text(
        json.dumps(rows[0]) + "\n" + json.dumps(bad) + "\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="one complete commit"):
        freeze_configuration(manifest=manifest, commit="abc", development_root=root)
