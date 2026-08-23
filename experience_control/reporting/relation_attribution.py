from __future__ import annotations

from collections import Counter
from pathlib import Path
from statistics import mean
from typing import Any, Mapping, Sequence

from experience_control.reporting.contextual_longmemeval import _atomic_markdown
from experiments.scientific_common import jsonl_rows


def _rate(values: Sequence[bool]) -> str:
    return "—" if not values else f"{sum(values) / len(values):.4f}"


def write_relation_attribution_report(
    *, output_root: Path, report_path: Path, expected: int = 120
) -> Path:
    rows = [
        row for row in jsonl_rows(output_root / "results.jsonl")
        if row.get("status") == "complete"
        and row.get("protocol") == "longmemeval-contextual-attribution-v1"
    ]
    labels = Counter(
        item["label"]
        for row in rows
        for item in row["review"]["member_attributions"]
    )
    evidence = [
        item for row in rows for item in row.get("validation_evidence", ())
    ]
    relation_evidence = [
        item for item in evidence if len(item["participant_memory_ids"]) >= 2
    ]
    sizes = [
        len(row["review"]["member_attributions"]) for row in rows
    ]
    lines = [
        "# LongMemEval 成员—关系归因与消融",
        "",
        f"完成任务：{len(rows)}/{expected}",
        "",
        "## 成员归因",
        "",
        "| 指标 | 累计值 |",
        "|---|---:|",
        f"| 有帮助 | {labels['helpful']} |",
        f"| 无明显作用 | {labels['no_clear_effect']} |",
        f"| 造成误导 | {labels['misleading']} |",
        f"| 平均归因成员数 | {mean(sizes):.4f} |" if sizes else "| 平均归因成员数 | — |",
        "",
        "## 受控重放",
        "",
        "| 指标 | 累计值 |",
        "|---|---:|",
        f"| 干预证据数 | {len(evidence)} |",
        f"| 总体支持率 | {_rate([bool(item['supported']) for item in evidence])} |",
        f"| 多成员关系支持率 | {_rate([bool(item['supported']) for item in relation_evidence])} |",
        f"| 升级为已验证规则 | {sum(len(row['rule_update']['validation_ids']) > 0 for row in rows)} |",
        "",
        "旧逐经验复盘和未完成干预行不进入本报告统计。",
    ]
    _atomic_markdown(report_path, "\n".join(lines))
    return report_path


__all__ = ["write_relation_attribution_report"]
