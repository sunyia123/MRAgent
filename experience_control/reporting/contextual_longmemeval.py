from __future__ import annotations

import os
from collections import defaultdict
from pathlib import Path
from statistics import mean
from tempfile import NamedTemporaryFile
from typing import Any, Iterable, Mapping, Sequence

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
        "| 实验设计 | Judge Accuracy | Answer F1 | Session Recall | Turn Recall | 平均经验数 | 平均经验 token | 平均选择调用 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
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
            f"{_rate(value['judge']['correct'] for value in available)} | "
            f"{_average(value['metrics']['answer_f1'] for value in available)} | "
            f"{_average(value['metrics']['session_evidence_recall'] for value in available)} | "
            f"{_average(value['metrics']['turn_evidence_recall'] for value in available)} | "
            f"{_average(len(value['selected_memory_ids']) for value in available)} | "
            f"{_average(value['selected_token_count'] for value in available)} | "
            f"{_average(value['selection_trace'].get('model_call_count', 0) for value in available)} |"
        )
    return lines


def _cost_table(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        for usage in row.get("api_usage", ()):
            grouped[str(usage["role"])].append(usage)
    lines = [
        "| 模型角色 | 请求数 | Prompt token | Completion token | 重试 | 延迟秒 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for role in sorted(grouped):
        values = grouped[role]
        prompt = [value.get("prompt_tokens") for value in values]
        completion = [value.get("completion_tokens") for value in values]
        lines.append(
            f"| {role} | {sum(int(value.get('request_count', 0)) for value in values)} | "
            f"{'—' if any(value is None for value in prompt) else sum(prompt)} | "
            f"{'—' if any(value is None for value in completion) else sum(completion)} | "
            f"{sum(int(value.get('retries', 0)) for value in values)} | "
            f"{sum(float(value.get('latency_seconds', 0)) for value in values):.2f} |"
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
        sections.extend(
            [
                f"## {split}",
                "",
                f"完成任务：{len(rows)}/{expected}  ",
                f"Git commit：`{next(iter(commits))}`  ",
                f"配置哈希：`{next(iter(hashes))}`",
                "",
                *_main_table(rows),
                "",
                "### 候选与失败类型",
                "",
                f"- Candidate Hit@12：{_rate(row['candidate_diagnostic']['candidate_hit_at_12'] for row in rows if row['candidate_diagnostic']['candidate_hit_at_12'] is not None)}",
                f"- 召回失败任务：{sum(row['candidate_diagnostic']['candidate_hit_at_12'] is False for row in rows)}",
                f"- Evidence 已入候选但核心集合方法回答错误：{sum(row['candidate_diagnostic']['candidate_hit_at_12'] is True and not row['methods']['contextual_set']['judge']['correct'] for row in rows)}",
                "",
                "### API 成本与缓存",
                "",
                *_cost_table(rows),
                "",
            ]
        )
    _atomic_markdown(report_path, "\n".join(sections))
    return report_path


__all__ = ["write_longmemeval_contextual_report"]
