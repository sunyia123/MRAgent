from __future__ import annotations

import os
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
from tempfile import NamedTemporaryFile
from typing import Any, Iterable, Mapping, Sequence

from experience_control.reporting.formal_statistics import (
    paired_bootstrap_interval,
    pareto_frontier,
)
from experiments.ablation_registry import LONGMEMEVAL_CONDITIONS
from experiments.scientific_common import jsonl_rows


def _average(values: Iterable[float | int | None]) -> str:
    usable = [float(value) for value in values if value is not None]
    return "—" if not usable else f"{mean(usable):.4f}"


def _rate(values: Iterable[bool]) -> str:
    usable = list(values)
    return "—" if not usable else f"{sum(usable) / len(usable):.4f}"


def _atomic_markdown(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, delete=False
    ) as output:
        output.write(text.rstrip() + "\n")
        temporary = Path(output.name)
    os.replace(temporary, path)


def _main_table(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    lines = [
        "| 实验设计 | N | Judge Accuracy | Answer F1 | Session Recall | Turn Recall | 平均经验数 | 平均经验 token | 平均选择调用 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for condition in LONGMEMEVAL_CONDITIONS:
        available = [
            row["methods"][condition.condition_id]
            for row in rows
            if condition.condition_id in row.get("methods", {})
        ]
        if not available:
            continue
        lines.append(
            f"| {condition.display_name} | "
            f"{len(available)} | "
            f"{_rate(value['judge']['correct'] for value in available)} | "
            f"{_average(value['metrics']['answer_f1'] for value in available)} | "
            f"{_average(value['metrics']['session_evidence_recall'] for value in available)} | "
            f"{_average(value['metrics']['turn_evidence_recall'] for value in available)} | "
            f"{_average(len(value['selected_memory_ids']) for value in available)} | "
            f"{_average(value['selected_token_count'] for value in available)} | "
            f"{_average(value['selection_trace'].get('model_call_count', 0) for value in available)} |"
        )
    return lines


def _stratified_table(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(row["candidate_diagnostic"].get("question_type", "unknown"))].append(row)
    lines = [
        "| 官方题型（仅离线分层） | N | 条件化集合选择 Accuracy | 关系盲 Accuracy |",
        "|---|---:|---:|---:|",
    ]
    for question_type, values in sorted(grouped.items()):
        lines.append(
            f"| {question_type} | {len(values)} | "
            f"{_rate(row['methods']['contextual_set']['judge']['correct'] for row in values)} | "
            f"{_rate(row['methods']['relation_blind_batch']['judge']['correct'] for row in values)} |"
        )
    return lines


def _evidence_count_table(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        diagnostic = row["candidate_diagnostic"]
        count = len(
            diagnostic.get("reference_turn_ids")
            or diagnostic.get("reference_session_ids")
            or ()
        )
        bucket = "0" if count == 0 else "1" if count == 1 else "2" if count == 2 else "3+"
        grouped[bucket].append(row)
    lines = [
        "| 官方 evidence 数量 | N | 条件化集合 Accuracy | Top-4 Accuracy |",
        "|---|---:|---:|---:|",
    ]
    for bucket in ("0", "1", "2", "3+"):
        values = grouped.get(bucket, ())
        if values:
            lines.append(
                f"| {bucket} | {len(values)} | "
                f"{_rate(row['methods']['contextual_set']['judge']['correct'] for row in values)} | "
                f"{_rate(row['methods']['hybrid_top4']['judge']['correct'] for row in values)} |"
            )
    return lines


def _paired_interval_table(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    comparisons = (
        ("Context − Top-4", "contextual_set", "hybrid_top4"),
        ("Context − 关系盲批量评分", "contextual_set", "relation_blind_batch"),
        ("Verifier − 基础集合", "contextual_verified", "contextual_set"),
        ("Verifier − 等调用关系盲控制", "contextual_verified", "equal_call_relation_blind"),
    )
    lines = [
        "| 配对比较 | Accuracy 差值 [95% CI] | F1 差值 [95% CI] |",
        "|---|---:|---:|",
    ]
    for label, left, right in comparisons:
        accuracy = paired_bootstrap_interval(
            [float(row["methods"][left]["judge"]["correct"]) for row in rows],
            [float(row["methods"][right]["judge"]["correct"]) for row in rows],
        )
        f1 = paired_bootstrap_interval(
            [float(row["methods"][left]["metrics"]["answer_f1"]) for row in rows],
            [float(row["methods"][right]["metrics"]["answer_f1"]) for row in rows],
        )
        lines.append(
            f"| {label} | {accuracy['estimate']:.4f} "
            f"[{accuracy['lower']:.4f}, {accuracy['upper']:.4f}] | "
            f"{f1['estimate']:.4f} [{f1['lower']:.4f}, {f1['upper']:.4f}] |"
        )
    return lines


def _pareto_lines(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    points = []
    names = {}
    for condition in LONGMEMEVAL_CONDITIONS:
        values = [
            row["methods"][condition.condition_id]
            for row in rows
            if condition.condition_id in row["methods"]
        ]
        if not values:
            continue
        points.append(
            (
                condition.condition_id,
                mean(float(value["selected_token_count"]) for value in values),
                mean(float(value["judge"]["correct"]) for value in values),
            )
        )
        names[condition.condition_id] = condition.display_name
    frontier = pareto_frontier(points)
    return [
        "- 非支配方法（上下文 token 越低、Accuracy 越高）："
        + "、".join(names[value] for value in frontier)
    ]


def _cost_table(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    grouped: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        usages = list(row.get("api_usage", ()))
        usages.extend(
            usage
            for method in row.get("methods", {}).values()
            for usage in method.get("baseline_api_usage", ())
        )
        for usage in usages:
            grouped[
                (
                    str(usage["role"]),
                    str(usage.get("evidence_target") or "未登记"),
                )
            ].append(usage)
    lines = [
        "| 模型角色 | 论文证据职责 | 请求数 | Prompt token | Completion token | 重试 | 延迟秒 | 供应商费用（元） |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for role, evidence_target in sorted(grouped):
        values = grouped[(role, evidence_target)]
        prompt = [value.get("prompt_tokens") for value in values]
        completion = [value.get("completion_tokens") for value in values]
        costs = [value.get("cost_cny") for value in values]
        lines.append(
            f"| {role} | {evidence_target} | "
            f"{sum(int(value.get('request_count', 0)) for value in values)} | "
            f"{'—' if any(value is None for value in prompt) else sum(prompt)} | "
            f"{'—' if any(value is None for value in completion) else sum(completion)} | "
            f"{sum(int(value.get('retries', 0)) for value in values)} | "
            f"{sum(float(value.get('latency_seconds', 0)) for value in values):.2f} | "
            f"{'未提供' if any(value is None for value in costs) else f'{sum(float(value) for value in costs):.4f}'} |"
        )
    return lines


def _comparison(
    rows: Sequence[Mapping[str, Any]], before: str, after: str
) -> dict[str, int | str]:
    pairs = [
        (row["methods"][before], row["methods"][after])
        for row in rows
        if before in row.get("methods", {}) and after in row.get("methods", {})
    ]
    changed = sum(
        tuple(left["selected_memory_ids"]) != tuple(right["selected_memory_ids"])
        for left, right in pairs
    )
    improved = sum(
        not left["judge"]["correct"] and right["judge"]["correct"]
        for left, right in pairs
    )
    harmed = sum(
        left["judge"]["correct"] and not right["judge"]["correct"]
        for left, right in pairs
    )
    return {
        "n": len(pairs),
        "set_changed": changed,
        "set_change_rate": "—" if not pairs else f"{changed / len(pairs):.4f}",
        "improved": improved,
        "harmed": harmed,
        "unchanged_correctness": len(pairs) - improved - harmed,
    }


def _comparison_lines(
    rows: Sequence[Mapping[str, Any]],
    comparisons: Sequence[tuple[str, str, str]],
) -> list[str]:
    lines = [
        "| 比较 | N | 集合变化 | 集合变化率 | 错→对 | 对→错 | 正确性不变 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for label, before, after in comparisons:
        value = _comparison(rows, before, after)
        lines.append(
            f"| {label} | {value['n']} | {value['set_changed']} | "
            f"{value['set_change_rate']} | {value['improved']} | "
            f"{value['harmed']} | {value['unchanged_correctness']} |"
        )
    return lines


def write_longmemeval_contextual_report(
    *,
    output_roots: Sequence[tuple[str, Path, int]],
    report_path: Path,
) -> Path:
    sections = [
        "# LongMemEval 任务—环境条件化集合选择",
        "",
        "本报告只汇总状态为 complete、配置哈希一致的正式实验行；旧逐候选结果不进入统计。",
        "",
        "## 研究问题与唯一变量",
        "",
        "- 条件化集合选择与混合检索的比较只改变是否执行集合级任务—环境决策。",
        "- 条件化集合选择与关系盲批量评分的比较固定候选集合与选择调用次数，只改变是否显式分析集合关系。",
        "- 集合验证与未验证条件复用同一次基础选择，只改变是否执行一次关系感知充分性检查。",
        "- 关系感知验证与等调用控制共享触发规则和调用次数，只改变额外调用是否分析经验关系。",
        "",
    ]
    for split, root, expected in output_roots:
        rows = [
            row
            for row in jsonl_rows(root / "results.jsonl")
            if row.get("status") == "complete"
            and row.get("protocol") == "longmemeval-contextual-rules-v1"
        ]
        if not rows:
            continue
        hashes = {row["config_hash"] for row in rows}
        commits = {row["git_commit"] for row in rows}
        if len(hashes) != 1 or len(commits) != 1:
            raise ValueError("report input mixes commits or configurations")
        completed_ids = {str(row["task_id"]) for row in rows}
        unresolved_failures = [
            failure
            for failure in jsonl_rows(root / "failures.jsonl")
            if str(failure.get("task_id")) not in completed_ids
        ]
        config = rows[0]["config"]
        relation_types = Counter(
            claim["relation_type"]
            for row in rows
            for claim in row["methods"]["contextual_set"]["selection_trace"].get(
                "relation_claims", ()
            )
        )
        verifier_values = [
            bool(row["methods"]["contextual_verified"]["selection_trace"].get("triggered"))
            for row in rows
        ]
        verifier_revisions = [
            tuple(row["methods"]["contextual_set"]["selected_memory_ids"])
            != tuple(row["methods"]["contextual_verified"]["selected_memory_ids"])
            for row in rows
            if row["methods"]["contextual_verified"]["selection_trace"].get(
                "triggered"
            )
        ]
        contribution_coverage = [
            len(
                row["methods"][condition]["selection_trace"].get(
                    "unique_contributions", ()
                )
            )
            == len(row["methods"][condition]["selected_memory_ids"])
            for row in rows
            for condition in ("set_without_context", "contextual_set")
        ]
        reader_cache = [
            bool(method["reader"].get("cached"))
            for row in rows
            for method in row["methods"].values()
        ]
        judge_cache = [
            bool(method["judge"].get("cached"))
            for row in rows
            for method in row["methods"].values()
        ]
        recall_failures = [
            str(row["task_id"])
            for row in rows
            if row["candidate_diagnostic"]["candidate_hit_at_12"] is False
        ]
        selection_failures = [
            str(row["task_id"])
            for row in rows
            if row["candidate_diagnostic"]["candidate_hit_at_12"] is True
            and not row["methods"]["contextual_set"]["judge"]["correct"]
        ]
        sections.extend(
            [
                f"## {split}",
                "",
                f"完成任务：{len(rows)}/{expected}  ",
                f"Git commit：`{next(iter(commits))}`  ",
                f"配置哈希：`{next(iter(hashes))}`  ",
                f"Manifest：`{config['manifest']}`  ",
                f"Manifest 哈希：`{config['manifest_hash']}`  ",
                f"模型：`{config['config']['model_id']}`，温度：`{config['config']['temperature']}`  ",
                f"Prompt 版本：`{config['prompt_versions']}`  ",
                f"概念契约：`{config['concept_contract_version']}`",
                "",
                *_main_table(rows),
                "",
                "### 候选与失败类型",
                "",
                f"- Candidate Hit@12：{_rate(row['candidate_diagnostic']['candidate_hit_at_12'] for row in rows if row['candidate_diagnostic']['candidate_hit_at_12'] is not None)}",
                f"- 召回失败任务：{sum(row['candidate_diagnostic']['candidate_hit_at_12'] is False for row in rows)}",
                f"- Evidence 已入候选但核心集合方法回答错误：{sum(row['candidate_diagnostic']['candidate_hit_at_12'] is True and not row['methods']['contextual_set']['judge']['correct'] for row in rows)}",
                f"- 未补齐失败任务：{len(unresolved_failures)}",
                f"- 召回失败案例（前 5 个）：{', '.join(recall_failures[:5]) or '无'}",
                f"- 选择或回答失败案例（前 5 个）：{', '.join(selection_failures[:5]) or '无'}",
                "",
                "### 集合验证、关系与缓存",
                "",
                f"- 集合验证触发率：{_rate(verifier_values)}",
                f"- 已触发任务的集合修订率：{_rate(verifier_revisions)}",
                f"- 关系声明总数：{sum(relation_types.values())}",
                f"- 关系类型：{dict(sorted(relation_types.items()))}",
                f"- 入选经验独有贡献覆盖率：{_rate(contribution_coverage)}",
                f"- Reader 内容缓存命中率：{_rate(reader_cache)}",
                f"- Judge 内容缓存命中率：{_rate(judge_cache)}",
                "",
                "### 预先规定的配对变化",
                "",
                *_comparison_lines(
                    rows,
                    (
                        ("加入 ContextState", "set_without_context", "contextual_set"),
                        (
                            "关系盲批量评分→集合关系判断",
                            "relation_blind_batch",
                            "contextual_set",
                        ),
                        (
                            "基础集合→关系感知 Verifier",
                            "contextual_set",
                            "contextual_verified",
                        ),
                        (
                            "等调用关系盲控制→关系感知 Verifier",
                            "equal_call_relation_blind",
                            "contextual_verified",
                        ),
                    ),
                ),
                "",
                "### 环境敏感题型分层",
                "",
                *_stratified_table(rows),
                "",
                "### Evidence 数量分层",
                "",
                *_evidence_count_table(rows),
                "",
                "### 质量—上下文成本帕累托前沿",
                "",
                *_pareto_lines(rows),
                *(
                    (
                        "",
                        "### 正式配对差异与 Bootstrap 区间",
                        "",
                        *_paired_interval_table(rows),
                    )
                    if len(rows) == expected and not unresolved_failures
                    else ()
                ),
                "",
                "### API 成本与缓存",
                "",
                *_cost_table(rows),
                "",
                "每个模型角色的调用均对应主结果、关系验证控制、回答、离线评价或成本分析。",
                "",
                (
                    "该 split 已完整；本报告支持上述预先规定比较的观察结果，不把未运行的归因或迁移实验写入结论。"
                    if len(rows) == expected and not unresolved_failures
                    else "当前为累计中途结果，不作为最终论文结论。"
                ),
                "",
            ]
        )
    _atomic_markdown(report_path, "\n".join(sections))
    return report_path


__all__ = ["write_longmemeval_contextual_report"]
