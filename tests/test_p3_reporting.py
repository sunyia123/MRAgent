import json

import pytest

from experience_control.audit.intervention_runner import InterventionRunner
from experience_control.core.models import CandidatePool, MemoryBundle, ReaderResult, TaskBrief
from experience_control.evaluation.usage_recorder import UsageRecord, UsageRecorder
from experience_control.reporting import rebuild_offline_summary
from experience_control.reporting.main_report import (
    render_cost_report,
    write_p3_reports,
)
from experiments.run_intervention_audit import run_development_intervention_audit


def _append_jsonl(path, rows):
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def test_offline_rebuild_preserves_missing_tokens_and_never_calls_model(tmp_path):
    raw_path = tmp_path / "raw.jsonl"
    judge_path = tmp_path / "judge.jsonl"
    usage_path = tmp_path / "usage.jsonl"
    rows = []
    for index in range(20):
        trace_path = tmp_path / "trace" / f"{index}.md"
        trace_path.parent.mkdir(parents=True, exist_ok=True)
        trace_path.write_text("# Raw trace\n", encoding="utf-8")
        rows.append(
            {
                "task_id": f"q{index}",
                "answer_f1": 1.0,
                "session_evidence_recall": 1.0,
                "turn_evidence_recall": 0.5,
                "config_hash": "cfg",
                "prompt_version": "v1",
                "raw_trace_path": f"trace/{index}.md",
            }
        )
    _append_jsonl(raw_path, rows)
    _append_jsonl(
        judge_path,
        [
            {"result": {"task_id": f"q{index}", "correct": True}}
            for index in range(20)
        ],
    )
    recorder = UsageRecorder(usage_path)
    for index in range(20):
        for role in ("selector", "reader", "reviewer", "judge"):
            recorder.record(
                UsageRecord(f"q{index}", role, 1, None, None, 0, 0.25)
            )

    summary = rebuild_offline_summary(raw_path, usage_path, judge_path)
    report = render_cost_report(summary)

    assert summary.complete_task_count == 20
    assert {role.role for role in summary.roles} == {
        "selector",
        "reader",
        "reviewer",
        "judge",
    }
    assert all(role.prompt_tokens is None for role in summary.roles)
    assert len(summary.task_roles) == 80
    assert "结论：**PASS**" in report
    assert "## 单题、单角色观测" in report
    assert "未提供" in report
    assert "费用：未记录，未根据 token 推算" in report


def test_existing_raw_rows_with_missing_provenance_fail_readiness(tmp_path):
    raw_path = tmp_path / "raw.jsonl"
    _append_jsonl(
        raw_path,
        [
            {
                "task_id": "q1",
                "answer_f1": 1.0,
                "session_evidence_recall": 1.0,
                "turn_evidence_recall": 1.0,
                "raw_trace_path": "missing.md",
            }
        ],
    )

    summary = rebuild_offline_summary(
        raw_path, tmp_path / "usage.jsonl", tmp_path / "judge.jsonl"
    )
    report = render_cost_report(summary)

    assert "| 实验配置 hash 完整 | FAIL |" in report
    assert "| Prompt 版本完整 | FAIL |" in report
    assert "| raw trace 完整 | FAIL |" in report


def test_judge_only_smoke_remains_pending_until_development_tasks_run(tmp_path):
    usage = UsageRecorder(tmp_path / "usage.jsonl")
    usage.record(UsageRecord("synthetic", "judge", 1, 10, 2, 0, 0.1))
    summary = rebuild_offline_summary(
        tmp_path / "missing-raw.jsonl",
        tmp_path / "usage.jsonl",
        tmp_path / "missing-judge.jsonl",
    )

    report = render_cost_report(summary)

    assert "结论：**PENDING**" in report
    assert "开发任务尚未运行；当前仅有角色：judge" in report


def test_cost_report_renders_frozen_workload_lower_bound(tmp_path):
    summary = rebuild_offline_summary(
        tmp_path / "raw.jsonl", tmp_path / "usage.jsonl", tmp_path / "judge.jsonl"
    )
    workload = {
        "longmemeval": {"task_count": 60, "session_count": 10, "visible_turn_count": 20},
        "locomo": {
            "conversation_count": 2,
            "question_count": 304,
            "session_count": 5,
            "visible_turn_count": 30,
        },
        "preprocessing_model_call_lower_bound": 30,
    }

    report = render_cost_report(summary, workload)

    assert "## 冻结工作量预检" in report
    assert "模型调用下界：30" in report


def test_reports_keep_missing_evidence_pending_and_explicit_failure(tmp_path):
    gate_path = tmp_path / "gates.jsonl"
    _append_jsonl(
        gate_path,
        [
            {
                "report": "candidate",
                "gate": "主要类型均存在有效候选",
                "status": "FAIL",
                "evidence": "开发结果未覆盖全部主要类型。",
            }
        ],
    )
    summary = rebuild_offline_summary(
        tmp_path / "missing-raw.jsonl",
        tmp_path / "missing-usage.jsonl",
        tmp_path / "missing-judge.jsonl",
    )

    written = write_p3_reports(tmp_path / "reports", gate_path, summary)

    candidate = written["candidate"].read_text(encoding="utf-8")
    acceptance = written["p3"].read_text(encoding="utf-8")
    assert "结论：**FAIL**" in candidate
    assert "缺少 raw 验收证据" in candidate
    assert "结论：**PENDING**" in acceptance
    assert set(written) == {
        "candidate",
        "longmemeval_dev",
        "locomo_dev",
        "p3",
        "cost",
    }


class _Reader:
    calls = 0

    def answer(self, task, bundles):
        self.calls += 1
        return ReaderResult("ok", (), "", "raw")


def _bundle():
    return MemoryBundle("m1", "m1", "fact", None, ("D1",), ("D1:1",), ("fact",))


def test_intervention_audit_rejects_test_manifest_before_reader_call(tmp_path):
    manifest_path = tmp_path / "test.json"
    manifest_path.write_text(
        json.dumps(
            {
                "split": "main_test",
                "freeze_boundary": {
                    "development_only": False,
                    "execution_requires_p3_human_acceptance": True,
                },
                "ids": ["q1"],
            }
        ),
        encoding="utf-8",
    )
    reader = _Reader()
    runner = InterventionRunner(reader)
    task = TaskBrief("q1", "question", (), (), (), None, "question")
    pool = CandidatePool("q1", (_bundle(),), 1, "fixed", "commit")

    with pytest.raises(ValueError, match="development-only"):
        run_development_intervention_audit(
            manifest_path=manifest_path,
            output_path=tmp_path / "audit.jsonl",
            runner=runner,
            task=task,
            pool=pool,
            selected_memory_ids=("m1",),
        )

    assert reader.calls == 0
    assert not (tmp_path / "audit.jsonl").exists()


def test_intervention_audit_appends_only_for_frozen_development_task(tmp_path):
    manifest_path = tmp_path / "dev.json"
    manifest_path.write_text(
        json.dumps(
            {
                "split": "development",
                "freeze_boundary": {"development_only": True},
                "ids": ["q1"],
            }
        ),
        encoding="utf-8",
    )
    output_path = tmp_path / "audit.jsonl"
    reader = _Reader()
    runner = InterventionRunner(reader)
    task = TaskBrief("q1", "question", (), (), (), None, "question")
    pool = CandidatePool("q1", (_bundle(),), 1, "fixed", "commit")

    count = run_development_intervention_audit(
        manifest_path=manifest_path,
        output_path=output_path,
        runner=runner,
        task=task,
        pool=pool,
        selected_memory_ids=("m1",),
    )

    assert count == 2
    assert len(output_path.read_text(encoding="utf-8").splitlines()) == 2


def test_intervention_audit_accepts_frozen_development_audit_subset(tmp_path):
    manifest_path = tmp_path / "audit-dev.json"
    manifest_path.write_text(
        json.dumps(
            {
                "split": "development_audit",
                "freeze_boundary": {"development_only": True},
                "ids": ["q1"],
            }
        ),
        encoding="utf-8",
    )
    runner = InterventionRunner(_Reader())

    count = run_development_intervention_audit(
        manifest_path=manifest_path,
        output_path=tmp_path / "audit.jsonl",
        runner=runner,
        task=TaskBrief("q1", "question", (), (), (), None, "question"),
        pool=CandidatePool("q1", (_bundle(),), 1, "fixed", "commit"),
        selected_memory_ids=("m1",),
    )

    assert count == 2
