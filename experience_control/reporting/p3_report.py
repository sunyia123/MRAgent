from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Literal

from experience_control.evaluation.usage_recorder import UsageRecorder


GateStatus = Literal["PASS", "FAIL", "PENDING"]


@dataclass(frozen=True)
class GateResult:
    name: str
    status: GateStatus
    evidence: str


@dataclass(frozen=True)
class RoleCostSummary:
    role: str
    request_count: int
    prompt_tokens: int | None
    completion_tokens: int | None
    retries: int
    latency_seconds: float


@dataclass(frozen=True)
class TaskRoleCostSummary:
    task_id: str
    role: str
    request_count: int
    prompt_tokens: int | None
    completion_tokens: int | None
    retries: int
    latency_seconds: float


@dataclass(frozen=True)
class OfflineEvaluationSummary:
    task_ids: tuple[str, ...]
    task_count: int
    complete_task_count: int
    metric_task_count: int
    judge_task_count: int
    usage_task_count: int
    roles: tuple[RoleCostSummary, ...]
    task_roles: tuple[TaskRoleCostSummary, ...]
    config_hash_complete: bool
    prompt_version_complete: bool
    raw_trace_complete: bool


def read_jsonl(path: str | Path) -> tuple[dict, ...]:
    source = Path(path)
    if not source.exists():
        return ()
    rows = []
    for line_number, line in enumerate(
        source.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        value = json.loads(line)
        if not isinstance(value, dict):
            raise ValueError(f"{source}:{line_number} must contain a JSON object")
        rows.append(value)
    return tuple(rows)


def _task_ids(rows: Iterable[dict]) -> set[str]:
    task_ids = set()
    for row in rows:
        task_id = row.get("run_task_id", row.get("task_id"))
        if not isinstance(task_id, str) or not task_id:
            raise ValueError("every raw result must have a non-empty task_id")
        task_ids.add(task_id)
    return task_ids


def _judge_task_ids(rows: Iterable[dict]) -> set[str]:
    task_ids = set()
    for row in rows:
        result = row.get("result")
        if not isinstance(result, dict):
            raise ValueError("every Judge row must contain a result object")
        task_id = result.get("task_id")
        if not isinstance(task_id, str) or not task_id:
            raise ValueError("every Judge result must have a non-empty task_id")
        if not isinstance(result.get("correct"), bool):
            raise ValueError("every Judge result must contain a boolean correct field")
        task_ids.add(task_id)
    return task_ids


def rebuild_offline_summary(
    raw_results_path: str | Path,
    usage_path: str | Path,
    judge_path: str | Path,
) -> OfflineEvaluationSummary:
    """Rebuild evaluation and role cost coverage without invoking any model."""

    raw_rows = tuple(
        row
        for row in read_jsonl(raw_results_path)
        if row.get("phase") == "offline_evaluation"
        or (row.get("phase") is None and row.get("stage") in {None, "complete"})
    )
    task_ids = _task_ids(raw_rows)
    metric_fields = {
        "answer_f1",
        "session_evidence_recall",
        "turn_evidence_recall",
    }
    metric_task_ids = {
        row.get("run_task_id", row["task_id"])
        for row in raw_rows
        if metric_fields.issubset(row)
    }
    judge_task_ids = _judge_task_ids(read_jsonl(judge_path))

    usage_recorder = UsageRecorder(usage_path)
    usage_records = usage_recorder.records()
    usage_task_ids = {record.task_id for record in usage_records}
    by_task_role = {}
    for record in usage_records:
        by_task_role.setdefault((record.task_id, record.role), []).append(record)
    task_roles = []
    for (task_id, role), records in sorted(by_task_role.items()):
        prompt_values = [record.prompt_tokens for record in records]
        completion_values = [record.completion_tokens for record in records]
        task_roles.append(
            TaskRoleCostSummary(
                task_id=task_id,
                role=role,
                request_count=sum(record.request_count for record in records),
                prompt_tokens=(
                    None
                    if any(value is None for value in prompt_values)
                    else sum(value for value in prompt_values if value is not None)
                ),
                completion_tokens=(
                    None
                    if any(value is None for value in completion_values)
                    else sum(value for value in completion_values if value is not None)
                ),
                retries=sum(record.retries for record in records),
                latency_seconds=sum(record.latency_seconds for record in records),
            )
        )
    roles = tuple(
        RoleCostSummary(
            role=summary.role,
            request_count=summary.request_count,
            prompt_tokens=summary.prompt_tokens,
            completion_tokens=summary.completion_tokens,
            retries=summary.retries,
            latency_seconds=summary.latency_seconds,
        )
        for _, summary in sorted(usage_recorder.summarize().items())
    )
    complete_task_ids = task_ids & metric_task_ids & judge_task_ids & usage_task_ids

    raw_base = Path(raw_results_path).parent

    def trace_exists(row: dict) -> bool:
        value = row.get("raw_trace_path")
        if not isinstance(value, str) or not value:
            return False
        path = Path(value)
        if not path.is_absolute():
            path = raw_base / path
        return path.is_file()

    return OfflineEvaluationSummary(
        task_ids=tuple(sorted(task_ids)),
        task_count=len(task_ids),
        complete_task_count=len(complete_task_ids),
        metric_task_count=len(task_ids & metric_task_ids),
        judge_task_count=len(task_ids & judge_task_ids),
        usage_task_count=len(task_ids & usage_task_ids),
        roles=roles,
        task_roles=tuple(task_roles),
        config_hash_complete=bool(raw_rows)
        and all(bool(row.get("config_hash")) for row in raw_rows),
        prompt_version_complete=bool(raw_rows)
        and all(bool(row.get("prompt_version")) for row in raw_rows),
        raw_trace_complete=bool(raw_rows) and all(trace_exists(row) for row in raw_rows),
    )


def _coverage_gate(name: str, present: int, expected: int) -> GateResult:
    if expected == 0:
        return GateResult(name, "PENDING", "尚无 raw 任务结果。")
    status: GateStatus = "PASS" if present == expected else "FAIL"
    return GateResult(name, status, f"覆盖 {present}/{expected} 个任务。")


def cost_readiness_gates(
    summary: OfflineEvaluationSummary,
    *,
    minimum_tasks: int = 20,
    required_roles: tuple[str, ...] = ("selector", "reader", "reviewer", "judge"),
) -> tuple[GateResult, ...]:
    if summary.task_count == 0:
        task_gate = GateResult(
            "至少 20 个任务可自动重建完整评价与成本",
            "PENDING",
            "尚无 raw 任务结果。",
        )
    else:
        enough = (
            summary.task_count >= minimum_tasks
            and summary.complete_task_count == summary.task_count
        )
        task_gate = GateResult(
            "至少 20 个任务可自动重建完整评价与成本",
            "PASS" if enough else "FAIL",
            (
                f"完整 {summary.complete_task_count}/{summary.task_count}；"
                f"最低任务数 {minimum_tasks}。"
            ),
        )

    observed_roles = {role.role for role in summary.roles}
    missing_roles = sorted(set(required_roles) - observed_roles)
    role_status: GateStatus
    if summary.task_count == 0:
        role_status = "PENDING"
    elif not summary.roles:
        role_status = "PENDING"
    else:
        role_status = "PASS" if not missing_roles else "FAIL"
    role_gate = GateResult(
        "模型角色分别统计请求、token、重试和延迟",
        role_status,
        (
            "开发任务尚未运行；当前仅有角色："
            + ", ".join(sorted(observed_roles))
            if summary.task_count == 0 and summary.roles
            else "已记录角色：" + ", ".join(sorted(observed_roles))
            if not missing_roles
            else "缺少角色：" + ", ".join(missing_roles)
        )
        if summary.roles
        else "尚无 usage 日志。",
    )
    task_role_map: dict[str, set[str]] = {}
    for row in summary.task_roles:
        task_role_map.setdefault(row.task_id, set()).add(row.role)
    complete_role_tasks = sum(
        set(required_roles).issubset(task_role_map.get(task_id, set()))
        for task_id in summary.task_ids
    )
    if summary.task_count == 0:
        task_role_status: GateStatus = "PENDING"
    else:
        task_role_status = (
            "PASS" if complete_role_tasks == summary.task_count else "FAIL"
        )
    task_role_gate = GateResult(
        "单题、单角色成本可重建",
        task_role_status,
        (
            f"完整角色覆盖 {complete_role_tasks}/{summary.task_count} 个任务。"
            if summary.task_count
            else "尚无 raw 任务结果。"
        ),
    )

    return (
        task_gate,
        _coverage_gate("F1 与 evidence 指标可重建", summary.metric_task_count, summary.task_count),
        _coverage_gate("固定 Judge 结果可重建", summary.judge_task_count, summary.task_count),
        _coverage_gate("任务成本观测可重建", summary.usage_task_count, summary.task_count),
        role_gate,
        task_role_gate,
        GateResult(
            "实验配置 hash 完整",
            "PASS"
            if summary.config_hash_complete
            else "PENDING"
            if summary.task_count == 0
            else "FAIL",
            "所有 raw 结果均记录配置 hash。"
            if summary.config_hash_complete
            else "缺少配置 hash 证据。",
        ),
        GateResult(
            "Prompt 版本完整",
            "PASS"
            if summary.prompt_version_complete
            else "PENDING"
            if summary.task_count == 0
            else "FAIL",
            "所有 raw 结果均记录 Prompt 版本。"
            if summary.prompt_version_complete
            else "缺少 Prompt 版本证据。",
        ),
        GateResult(
            "raw trace 完整",
            "PASS"
            if summary.raw_trace_complete
            else "PENDING"
            if summary.task_count == 0
            else "FAIL",
            "所有 raw 结果均记录 raw trace 路径。"
            if summary.raw_trace_complete
            else "缺少 raw trace 证据。",
        ),
        GateResult(
            "不填补供应商未返回的 token 或费用",
            "PASS" if summary.roles else "PENDING",
            (
                "聚合仅保留供应商日志值；缺失 token 显示为未提供，费用不估算。"
                if summary.roles
                else "尚无 usage 日志可验证缺失值保留行为。"
            ),
        ),
    )


def load_gate_evidence(
    path: str | Path,
    report: str,
    required_gate_names: Iterable[str],
) -> tuple[GateResult, ...]:
    latest: dict[str, GateResult] = {}
    for row in read_jsonl(path):
        if row.get("report") != report:
            continue
        name = row.get("gate")
        status = row.get("status")
        evidence = row.get("evidence")
        if not isinstance(name, str) or not name:
            raise ValueError("gate evidence must have a non-empty gate name")
        if status not in {"PASS", "FAIL", "PENDING"}:
            raise ValueError("gate evidence status must be PASS, FAIL, or PENDING")
        if not isinstance(evidence, str) or not evidence:
            raise ValueError("gate evidence must contain non-empty evidence")
        latest[name] = GateResult(name, status, evidence)
    return tuple(
        latest.get(name, GateResult(name, "PENDING", "缺少 raw 验收证据。"))
        for name in required_gate_names
    )


def overall_status(gates: Iterable[GateResult]) -> GateStatus:
    statuses = {gate.status for gate in gates}
    if "FAIL" in statuses:
        return "FAIL"
    if "PENDING" in statuses or not statuses:
        return "PENDING"
    return "PASS"
