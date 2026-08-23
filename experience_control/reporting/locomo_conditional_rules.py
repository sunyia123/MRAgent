from __future__ import annotations

from pathlib import Path
from statistics import mean
from typing import Any, Mapping

from experience_control.reporting.contextual_longmemeval import _atomic_markdown
from experiments.ablation_registry import LOCOMO_CONDITIONS
from experiments.scientific_common import jsonl_rows


def _accuracy(values):
    values = list(values)
    return None if not values else sum(values) / len(values)


def _delta(row: Mapping[str, Any], condition_id: str, target: str) -> float:
    baseline = bool(row["conditions"]["no_writeback"][target]["judge"]["correct"])
    value = bool(row["conditions"][condition_id][target]["judge"]["correct"])
    return float(value) - float(baseline)


def write_locomo_conditional_report(
    *, output_root: Path, report_path: Path, expected_conversations: int
) -> Path:
    rows = [
        row for row in jsonl_rows(output_root / "results.jsonl")
        if row.get("status") == "complete"
        and row.get("protocol") == "locomo-conditional-rules-v1"
    ]
    conversations = {row["conversation_id"] for row in rows}
    lines = [
        "# LoCoMo 条件化使用规则与迁移",
        "",
        f"完成对话：{len(conversations)}/{expected_conversations}  ",
        f"完成迁移链：{len(rows)}",
        "",
        "| 实验设计 | 条件匹配 Accuracy | 条件不匹配 Accuracy | 无关 Accuracy | 条件化迁移差 | 选择性迁移差 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for condition in LOCOMO_CONDITIONS:
        if not rows:
            values = ["—"] * 5
        else:
            matched = _accuracy(
                row["conditions"][condition.condition_id]["matched"]["judge"]["correct"]
                for row in rows
            )
            mismatched = _accuracy(
                row["conditions"][condition.condition_id]["mismatched"]["judge"]["correct"]
                for row in rows
            )
            unrelated = _accuracy(
                row["conditions"][condition.condition_id]["unrelated"]["judge"]["correct"]
                for row in rows
            )
            conditional = mean(
                _delta(row, condition.condition_id, "matched")
                - _delta(row, condition.condition_id, "mismatched")
                for row in rows
            )
            selective = mean(
                _delta(row, condition.condition_id, "matched")
                - _delta(row, condition.condition_id, "unrelated")
                for row in rows
            )
            values = [
                f"{matched:.4f}", f"{mismatched:.4f}", f"{unrelated:.4f}",
                f"{conditional:.4f}", f"{selective:.4f}",
            ]
        lines.append(f"| {condition.display_name} | " + " | ".join(values) + " |")
    lines.extend(
        [
            "",
            "源问题的选择、Reader、Judge、Reviewer 和规则提议在所有条件间共享；各条件只改变规则持久化和本地执行策略。",
        ]
    )
    _atomic_markdown(report_path, "\n".join(lines))
    return report_path


__all__ = ["write_locomo_conditional_report"]
