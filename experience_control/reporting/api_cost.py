from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any, Mapping, Sequence

from experience_control.reporting.contextual_longmemeval import _atomic_markdown
from experiments.scientific_common import jsonl_rows


def write_api_cost_report(
    *, roots: Sequence[tuple[str, Path]], report_path: Path
) -> Path:
    grouped: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for experiment, root in roots:
        for row in jsonl_rows(root / "usage.jsonl"):
            grouped[(experiment, str(row.get("role", "unknown")))].append(row)
        for row in jsonl_rows(root / "embedding_usage.jsonl"):
            grouped[(experiment, str(row.get("role", "embedding")))].append(row)
    lines = [
        "# API 成本与缓存命中",
        "",
        "| 实验 | 角色 | 请求数 | Prompt token | Completion token | 重试 | 延迟秒 |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for (experiment, role), values in sorted(grouped.items()):
        prompt = [value.get("prompt_tokens") for value in values]
        completion = [value.get("completion_tokens") for value in values]
        lines.append(
            f"| {experiment} | {role} | "
            f"{sum(int(value.get('request_count', 0)) for value in values)} | "
            f"{'—' if any(value is None for value in prompt) else sum(prompt)} | "
            f"{'—' if any(value is None for value in completion) else sum(completion)} | "
            f"{sum(int(value.get('retries', 0)) for value in values)} | "
            f"{sum(float(value.get('latency_seconds', 0)) for value in values):.2f} |"
        )
    _atomic_markdown(report_path, "\n".join(lines))
    return report_path


__all__ = ["write_api_cost_report"]
