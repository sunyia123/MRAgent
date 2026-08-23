import json

import pytest

from experience_control.reporting.formal_delivery import (
    ATTRIBUTION_REPORT,
    CASE_REPORT,
    COST_REPORT,
    CROSS_DATASET_REPORT,
    LOCOMO_REPORT,
    LONGMEMEVAL_REPORT,
    _case_lines,
    _formal_rows,
    locomo_formal_output_root,
)
from experiments.scientific_common import ROOT


def _append(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as output:
        output.write(json.dumps(value) + "\n")


def _selection(task_id, *, candidate_hit, top4_correct, selected_correct, recall):
    def method(ids, correct, evidence_recall):
        return {
            "selected_memory_ids": ids,
            "judge": {"correct": correct},
            "metrics": {
                "turn_evidence_recall": evidence_recall,
                "answer_f1": float(correct),
            },
        }

    return {
        "task_id": task_id,
        "candidate_diagnostic": {"candidate_hit_at_12": candidate_hit},
        "methods": {
            "hybrid_top4": method(["M1", "M2", "M3", "M4"], top4_correct, 1.0),
            "contextual_set": method(["M1", "M2"], selected_correct, recall),
        },
    }


def _target(correct):
    return {"judge": {"correct": correct}}


def test_formal_output_names_and_locomo_scope_are_exact():
    commit = "a" * 40
    assert LONGMEMEVAL_REPORT.name == "LongMemEval_任务环境条件化经验集合选择_正式结果.md"
    assert ATTRIBUTION_REPORT.name == "LongMemEval_经验成员关系归因与受控重放_正式结果.md"
    assert LOCOMO_REPORT.name == "LoCoMo_条件化经验使用规则与选择性迁移_正式结果.md"
    assert CROSS_DATASET_REPORT.name == "跨数据集方法与消融总结.md"
    assert COST_REPORT.name == "API成本与上下文压缩总结.md"
    assert CASE_REPORT.name == "典型案例与失败类型.md"
    assert locomo_formal_output_root(commit) == (
        ROOT
        / "runs"
        / "scientific"
        / "locomo_conditional_rules"
        / commit
        / "main_test"
    )


def test_formal_rows_require_complete_unique_same_commit(tmp_path):
    commit = "a" * 40
    root = tmp_path / "run"
    row = {
        "status": "complete",
        "protocol": "p1",
        "task_id": "q1",
        "git_commit": commit,
        "config_hash": "c1",
    }
    _append(root / "results.jsonl", row)
    assert len(
        _formal_rows(
            root,
            protocol="p1",
            commit=commit,
            id_field="task_id",
            expected=1,
        )
    ) == 1
    with pytest.raises(RuntimeError, match="2 unique"):
        _formal_rows(
            root,
            protocol="p1",
            commit=commit,
            id_field="task_id",
            expected=2,
        )


def test_case_report_separates_selection_reader_and_transfer_failures():
    selection = (
        _selection(
            "q1",
            candidate_hit=True,
            top4_correct=True,
            selected_correct=False,
            recall=0.5,
        ),
        _selection(
            "q2",
            candidate_hit=True,
            top4_correct=False,
            selected_correct=True,
            recall=1.0,
        ),
        _selection(
            "q3",
            candidate_hit=False,
            top4_correct=False,
            selected_correct=False,
            recall=0.0,
        ),
        _selection(
            "q4",
            candidate_hit=True,
            top4_correct=False,
            selected_correct=False,
            recall=1.0,
        ),
    )
    attribution = (
        {
            "task_id": "a1",
            "validation_evidence": (
                {"verdict": "contradicted"},
                {"verdict": "inconclusive"},
            ),
        },
    )
    locomo = (
        {
            "chain_id": "c1",
            "conditions": {
                "no_writeback": {
                    "matched": _target(False),
                    "mismatched": _target(False),
                    "unrelated": _target(False),
                },
                "validated_rules": {
                    "matched": _target(True),
                    "mismatched": _target(False),
                    "unrelated": _target(False),
                },
            },
        },
    )
    report = "\n".join(_case_lines(selection, attribution, locomo))
    assert "| 召回失败 | 1 | q3 |" in report
    assert "| 选择漏证据 | 1 | q1 |" in report
    assert "| 选择充分但 Reader 失败 | 1 | q4 |" in report
    assert "q1（删掉官方证据）" in report
    assert "| 有益重排 | 1 | q2 |" in report
    assert "| 归因被重放反驳 | 1 | a1 |" in report
    assert "| LoCoMo 选择性正迁移 | 1 | c1 |" in report
