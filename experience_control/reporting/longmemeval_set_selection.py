from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from statistics import mean
from typing import Any, Iterable, Mapping, Sequence

from experiments.scientific_common import jsonl_rows


METHODS = ("L0", "L1", "L3", "L4", "L5", "L6", "L7")


def _average(values: Iterable[float | int | None]) -> str:
    usable = [float(value) for value in values if value is not None]
    return "—" if not usable else f"{mean(usable):.4f}"


def _rate(values: Iterable[bool]) -> str:
    usable = list(values)
    return "—" if not usable else f"{sum(usable) / len(usable):.4f}"


def _main_table(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    lines = [
        "| 方法 | Judge Accuracy | Answer F1 | Session Recall | Turn Recall | 平均经验数 | 平均经验 token | 平均选择调用 | 平均 Reader 调用 | 平均 Judge 调用 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for method in METHODS:
        values = [row["methods"][method] for row in rows]
        lines.append(
            f"| {method} | "
            f"{_rate(value['judge']['correct'] for value in values)} | "
            f"{_average(value['metrics']['answer_f1'] for value in values)} | "
            f"{_average(value['metrics']['session_evidence_recall'] for value in values)} | "
            f"{_average(value['metrics']['turn_evidence_recall'] for value in values)} | "
            f"{_average(len(value['selected_memory_ids']) for value in values)} | "
            f"{_average(value['selected_token_count'] for value in values)} | "
            f"{_average(value['selection_trace'].get('model_call_count', 0) for value in values)} | "
            f"{_average(0 if value['reader']['cached'] else 1 for value in values)} | "
            f"{_average(0 if value['judge']['cached'] else 1 for value in values)} |"
        )
    return lines


def _selection_table(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    changed = [
        row["methods"]["L3"]["selected_memory_ids"]
        != row["methods"]["L4"]["selected_memory_ids"]
        for row in rows
    ]
    beneficial = [
        not row["methods"]["L3"]["judge"]["correct"]
        and row["methods"]["L4"]["judge"]["correct"]
        for row in rows
    ]
    harmful = [
        row["methods"]["L3"]["judge"]["correct"]
        and not row["methods"]["L4"]["judge"]["correct"]
        for row in rows
    ]
    sizes = [len(row["methods"]["L4"]["selected_memory_ids"]) for row in rows]
    return [
        "| 指标 | 累计值 |",
        "|---|---:|",
        f"| L3/L4 最终集合变化率 | {_rate(changed)} |",
        f"| L4 相对 L3 有益变化率 | {_rate(beneficial)} |",
        f"| L4 相对 L3 有害变化率 | {_rate(harmful)} |",
        f"| L4 空集合比例 | {_rate(size == 0 for size in sizes)} |",
        f"| L4 单条经验比例 | {_rate(size == 1 for size in sizes)} |",
        f"| L4 多条经验比例 | {_rate(size > 1 for size in sizes)} |",
    ]


def _verification_table(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    traces = [row["methods"]["L5"]["selection_trace"] for row in rows]
    return [
        "| 指标 | 累计值 |",
        "|---|---:|",
        f"| L5 触发率 | {_rate(trace['triggered'] for trace in traces)} |",
        f"| L5 删除经验数 | {sum(len(trace['removed_memory_ids']) for trace in traces)} |",
        f"| L5 新加入经验数 | {sum(len(trace['added_memory_ids']) for trace in traces)} |",
        "| L5 相对 L4 恢复正确题数 | "
        + str(
            sum(
                not row["methods"]["L4"]["judge"]["correct"]
                and row["methods"]["L5"]["judge"]["correct"]
                for row in rows
            )
        )
        + " |",
        "| L5 正确且 L6 错误题数 | "
        + str(
            sum(
                row["methods"]["L5"]["judge"]["correct"]
                and not row["methods"]["L6"]["judge"]["correct"]
                for row in rows
            )
        )
        + " |",
    ]


def _candidate_table(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    hits = [
        row["candidate_diagnostic"]["candidate_hit_at_12"]
        for row in rows
        if row["candidate_diagnostic"]["candidate_hit_at_12"] is not None
    ]
    hit_rows = [
        row
        for row in rows
        if row["candidate_diagnostic"]["candidate_hit_at_12"] is True
    ]
    l7_accuracy = mean(
        row["methods"]["L7"]["judge"]["correct"] for row in rows
    )
    l1_accuracy = mean(
        row["methods"]["L1"]["judge"]["correct"] for row in rows
    )
    return [
        "| 指标 | 累计值 |",
        "|---|---:|",
        f"| Candidate Hit@12 | {_rate(hits)} |",
        "| Candidate evidence recall | "
        + _average(
            row["candidate_diagnostic"]["candidate_evidence_recall"] for row in rows
        )
        + " |",
        f"| Evidence 已入候选子集 L4 Accuracy | {_rate(row['methods']['L4']['judge']['correct'] for row in hit_rows)} |",
        f"| L7-L1 Judge Accuracy 差 | {l7_accuracy - l1_accuracy:.4f} |",
        f"| 召回失败题数 | {sum(value is False for value in hits)} |",
        "| 选择或回答失败题数（Evidence 已入候选且 L4 错） | "
        + str(
            sum(
                not row["methods"]["L4"]["judge"]["correct"]
                for row in hit_rows
            )
        )
        + " |",
        "| 官方证据上界 Judge Accuracy | "
        + _rate(
            row["candidate_diagnostic"]["candidate_official_evidence_upper_bound_correct"]
            for row in rows
        )
        + " |",
    ]


def _cost_table(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        for usage in row.get("api_usage", ()):
            grouped[str(usage["role"])].append(usage)
    lines = [
        "| 角色 | 请求数 | Prompt token | Completion token | 重试 | 延迟秒 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for role in sorted(grouped):
        values = grouped[role]
        prompt = [value.get("prompt_tokens") for value in values]
        completion = [value.get("completion_tokens") for value in values]
        lines.append(
            f"| {role} | {sum(int(value['request_count']) for value in values)} | "
            f"{'—' if any(value is None for value in prompt) else sum(prompt)} | "
            f"{'—' if any(value is None for value in completion) else sum(completion)} | "
            f"{sum(int(value.get('retries', 0)) for value in values)} | "
            f"{sum(float(value.get('latency_seconds', 0)) for value in values):.2f} |"
        )
    return lines


def write_report(
    *, output_roots: Sequence[tuple[str, Path, int]], report_path: Path
) -> Path:
    sections = [
        "# LongMemEval 集合选择结果",
        "",
        "研究问题：一次性最小充分经验集选择是否优于普通检索与关系盲批量评分，关系感知验证是否优于等调用控制。",
        "",
    ]
    for split, root, expected in output_roots:
        rows = jsonl_rows(root / "results.jsonl")
        if not rows:
            continue
        sections.extend(
            [
                f"## {split}",
                "",
                f"Git commit：`{rows[0]['git_commit']}`  ",
                f"累计完成：{len(rows)}/{expected}  ",
                f"配置哈希：`{rows[0]['config_hash']}`",
                "",
                "### 主结果",
                "",
                *_main_table(rows),
                "",
                "L2 原始 MRAgent 作为独立端到端基线运行，不是 L3—L6 的前置步骤；其匹配模型结果单独合并，不以固定融合前 4 项代称。",
                "",
                "### 集合选择",
                "",
                *_selection_table(rows),
                "",
                "### 集合验证",
                "",
                *_verification_table(rows),
                "",
                "### 候选池诊断",
                "",
                *_candidate_table(rows),
                "",
                "### API 成本与延迟",
                "",
                *_cost_table(rows),
                "",
            ]
        )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        "\n".join(sections).rstrip() + "\n", encoding="utf-8", newline="\n"
    )
    return report_path


__all__ = ["METHODS", "write_report"]
