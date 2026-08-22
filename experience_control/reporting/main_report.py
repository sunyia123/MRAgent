from __future__ import annotations

import argparse
from pathlib import Path

from experience_control.reporting.p3_report import (
    GateResult,
    OfflineEvaluationSummary,
    cost_readiness_gates,
    load_gate_evidence,
    overall_status,
)


REPORT_GATES = {
    "candidate": (
        "主要类型均存在有效候选",
        "候选池内存在可恢复任务",
        "candidate oracle 高于普通 Top-K 或形成足够可恢复案例",
        "LoCoMo 已知漏召回原因已定位并记录",
    ),
    "longmemeval_dev": (
        "D3 与 D4 的选择差异已检查",
        "D4 与 D5 的选择差异已检查",
        "Pair 触发率不是全触发或从不触发",
        "最终经验数已记录",
        "Reader 引用率已记录",
        "候选顺序敏感性已审计",
        "自然语言输出最终解析率为 100%",
        "按角色调用成本已记录",
    ),
    "locomo_dev": (
        "sidecar 进入后续问题",
        "标准答案和完整问题未进入写回",
        "任务顺序已冻结",
        "相关迁移与无关对照规则已冻结",
        "sidecar 不跨 conversation 泄漏",
        "完整测试成本可估算",
    ),
    "p3": (
        "P3 全部单元测试和集成测试通过",
        "核心代码无数据集分支",
        "原始 MRAgent 路径仍可运行",
        "大模型自然语言输出最终解析率 100%",
        "选择预算、组合预算和重试预算均生效",
        "Reader 只见最终经验",
        "Reviewer 只在结果产生后运行",
        "sidecar 不修改原始事实",
        "主要类型均存在有效候选",
        "候选池内存在可恢复任务",
        "candidate oracle 明显高于普通 Top-K 或形成足够可恢复案例",
        "LoCoMo 已知漏召回原因已定位和记录",
        "并非所有候选都被纳入",
        "并非所有候选都被排除",
        "Pair 不对所有任务触发",
        "Pair 并非从不触发",
        "Reader 未大量忽略选中经验",
        "选择结果不完全由候选顺序决定",
        "每条已选经验有唯一三分类结果",
        "复盘结果可被审计程序读取",
        "开发审计优于多数类或随机基线",
        "复盘一致性不足时自动写回保持禁用",
        "已获得单题、单角色实际请求、token 和延迟",
        "可估算正式主实验预算",
        "主实验配置不会触发无界调用",
    ),
}


def _render_gate_table(gates: tuple[GateResult, ...]) -> str:
    lines = ["| 门槛 | 状态 | 证据 |", "|---|---|---|"]
    for gate in gates:
        evidence = gate.evidence.replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {gate.name} | {gate.status} | {evidence} |")
    return "\n".join(lines)


def render_gate_report(title: str, gates: tuple[GateResult, ...]) -> str:
    status = overall_status(gates)
    return (
        f"# {title}\n\n"
        f"结论：**{status}**\n\n"
        f"{_render_gate_table(gates)}\n\n"
        "本报告仅由本地 append-only JSONL 证据重建；PENDING 不视为通过。\n"
    )


def render_cost_report(summary: OfflineEvaluationSummary) -> str:
    gates = cost_readiness_gates(summary)
    role_lines = [
        "| 角色 | 请求数 | Prompt tokens | Completion tokens | 重试 | 延迟（秒） |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for role in summary.roles:
        prompt_tokens = "未提供" if role.prompt_tokens is None else str(role.prompt_tokens)
        completion_tokens = (
            "未提供" if role.completion_tokens is None else str(role.completion_tokens)
        )
        role_lines.append(
            f"| {role.role} | {role.request_count} | {prompt_tokens} | "
            f"{completion_tokens} | {role.retries} | {role.latency_seconds:.3f} |"
        )
    if not summary.roles:
        role_lines.append("| 未运行 | 0 | 未提供 | 未提供 | 0 | 0.000 |")
    task_role_lines = [
        "| 任务 | 角色 | 请求数 | Prompt tokens | Completion tokens | 重试 | 延迟（秒） |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for row in summary.task_roles:
        prompt_tokens = "未提供" if row.prompt_tokens is None else str(row.prompt_tokens)
        completion_tokens = (
            "未提供" if row.completion_tokens is None else str(row.completion_tokens)
        )
        task_role_lines.append(
            f"| {row.task_id} | {row.role} | {row.request_count} | {prompt_tokens} | "
            f"{completion_tokens} | {row.retries} | {row.latency_seconds:.3f} |"
        )
    if not summary.task_roles:
        task_role_lines.append("| 未运行 | 未运行 | 0 | 未提供 | 未提供 | 0 | 0.000 |")
    return (
        "# 成本与评价就绪报告\n\n"
        f"结论：**{overall_status(gates)}**\n\n"
        f"{_render_gate_table(gates)}\n\n"
        "## 按角色观测\n\n"
        + "\n".join(role_lines)
        + "\n\n## 单题、单角色观测\n\n"
        + "\n".join(task_role_lines)
        + "\n\n费用：未记录，未根据 token 推算。\n"
    )


def write_p3_reports(
    output_dir: str | Path,
    gate_evidence_path: str | Path,
    summary: OfflineEvaluationSummary,
) -> dict[str, Path]:
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    specs = {
        "candidate": ("03_candidate_pool_dev_report.md", "候选池开发报告"),
        "longmemeval_dev": ("05_longmemeval_p3_dev.md", "LongMemEval P3 开发报告"),
        "locomo_dev": ("06_locomo_p3_dev.md", "LoCoMo P3 开发报告"),
        "p3": ("P3_acceptance_report.md", "P3 验收报告"),
    }
    written = {}
    for report, (filename, title) in specs.items():
        gates = load_gate_evidence(
            gate_evidence_path, report, REPORT_GATES[report]
        )
        target = output / filename
        target.write_text(render_gate_report(title, gates), encoding="utf-8")
        written[report] = target

    cost_target = output / "04_cost_and_evaluation_readiness.md"
    cost_target.write_text(render_cost_report(summary), encoding="utf-8")
    written["cost"] = cost_target
    return written


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Rebuild P3 Markdown reports from local JSONL logs."
    )
    parser.add_argument("--raw-results", required=True)
    parser.add_argument("--usage", required=True)
    parser.add_argument("--judge", required=True)
    parser.add_argument("--gate-evidence", required=True)
    parser.add_argument("--output-dir", default="reports")
    args = parser.parse_args()

    from experience_control.reporting.p3_report import rebuild_offline_summary

    summary = rebuild_offline_summary(args.raw_results, args.usage, args.judge)
    write_p3_reports(args.output_dir, args.gate_evidence, summary)


if __name__ == "__main__":
    main()
