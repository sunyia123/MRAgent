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


def _method_table(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    lines = [
        "| 方法 | Judge Accuracy | Answer F1 | Session Recall | Turn Recall | 平均经验数 | 平均经验 token |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for method in METHODS:
        values = [row["methods"][method] for row in rows if method in row["methods"]]
        lines.append(
            "| "
            + " | ".join(
                (
                    method,
                    _rate(value["judge"]["correct"] for value in values),
                    _average(value["metrics"]["answer_f1"] for value in values),
                    _average(
                        value["metrics"]["session_evidence_recall"] for value in values
                    ),
                    _average(
                        value["metrics"]["turn_evidence_recall"] for value in values
                    ),
                    _average(len(value["selected_memory_ids"]) for value in values),
                    _average(value["selected_token_count"] for value in values),
                )
            )
            + " |"
        )
    return lines


def _selection_table(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    changed = []
    beneficial = []
    harmful = []
    replacements = []
    for row in rows:
        methods = row["methods"]
        l3, l4 = methods["L3"], methods["L4"]
        changed.append(l3["selected_memory_ids"] != l4["selected_memory_ids"])
        beneficial.append(not l3["judge"]["correct"] and l4["judge"]["correct"])
        harmful.append(l3["judge"]["correct"] and not l4["judge"]["correct"])
        replacements.append(bool(l4["selection_trace"]["replacements"]))
    return [
        "| 指标 | 累计值 |",
        "|---|---:|",
        f"| L3/L4 最终集合变化率 | {_rate(changed)} |",
        f"| L3→L4 有益变化率 | {_rate(beneficial)} |",
        f"| L3→L4 有害变化率 | {_rate(harmful)} |",
        f"| L4 替换率 | {_rate(replacements)} |",
    ]


def _pair_table(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    triggered = [
        bool(row["methods"]["L5"]["selection_trace"]["extra_trace"]["triggered"])
        for row in rows
    ]
    recovered = [
        not row["methods"]["L4"]["judge"]["correct"]
        and row["methods"]["L5"]["judge"]["correct"]
        for row in rows
    ]
    l5_over_l6 = [
        row["methods"]["L5"]["judge"]["correct"]
        and not row["methods"]["L6"]["judge"]["correct"]
        for row in rows
    ]
    return [
        "| 指标 | 累计值 |",
        "|---|---:|",
        f"| Pair 触发率 | {_rate(triggered)} |",
        f"| L5 相对 L4 新恢复题数 | {sum(recovered)} |",
        f"| L5 正确且 L6 错误题数 | {sum(l5_over_l6)} |",
        "| L5/L6 额外调用一致 | "
        + str(
            all(
                row["methods"]["L5"]["selection_trace"]["extra_model_call_count"]
                == row["methods"]["L6"]["selection_trace"]["extra_model_call_count"]
                for row in rows
            )
        )
        + " |",
    ]


def _candidate_table(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    hit_values = [
        row["candidate_diagnostic"]["candidate_hit_at_12"]
        for row in rows
        if row["candidate_diagnostic"]["candidate_hit_at_12"] is not None
    ]
    return [
        "| 指标 | 累计值 |",
        "|---|---:|",
        f"| Candidate Hit@12 | {_rate(hit_values)} |",
        "| Candidate evidence recall | "
        + _average(
            row["candidate_diagnostic"]["candidate_evidence_recall"] for row in rows
        )
        + " |",
        "| 官方证据 Reader 上界 Judge Accuracy | "
        + _rate(
            row["candidate_diagnostic"]["candidate_official_evidence_upper_bound_correct"]
            for row in rows
        )
        + " |",
    ]


def _cost_table(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        for usage in (
            *row.get("source_api_usage", ()),
            *row.get("api_usage", ()),
        ):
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


def _type_table(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    types = sorted({row["candidate_diagnostic"]["question_type"] for row in rows})
    lines = [
        "| 题型 | 数量 | L3 Judge | L4 Judge | L5 Judge | L6 Judge |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for question_type in types:
        subset = [
            row
            for row in rows
            if row["candidate_diagnostic"]["question_type"] == question_type
        ]
        rates = [
            _rate(row["methods"][method]["judge"]["correct"] for row in subset)
            for method in ("L3", "L4", "L5", "L6")
        ]
        lines.append(
            f"| {question_type} | {len(subset)} | " + " | ".join(rates) + " |"
        )
    return lines


def write_report(
    *, output_roots: Sequence[tuple[str, Path, int]], report_path: Path
) -> Path:
    sections = ["# LongMemEval 经验选择实验结果", ""]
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
                *_method_table(rows),
                "",
                "### 选择机制",
                "",
                *_selection_table(rows),
                "",
                "### 组合机制",
                "",
                *_pair_table(rows),
                "",
                "### 候选池诊断",
                "",
                *_candidate_table(rows),
                "",
                "### 题型分层",
                "",
                *_type_table(rows),
                "",
                "### API 成本与延迟",
                "",
                *_cost_table(rows),
                "",
            ]
        )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(sections).rstrip() + "\n", encoding="utf-8", newline="\n")
    return report_path
