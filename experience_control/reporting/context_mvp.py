from __future__ import annotations

import json
import os
from collections import Counter
from pathlib import Path
from statistics import mean
from tempfile import NamedTemporaryFile
from typing import Iterable, Mapping


METHODS = (
    "no_history",
    "hybrid_top4",
    "set_without_context",
    "set_with_context",
)
METHOD_NAMES = {
    "no_history": "无历史经验回答",
    "hybrid_top4": "混合检索前四项经验",
    "set_without_context": "无任务—环境信息集合选择",
    "set_with_context": "有任务—环境信息集合选择",
}


def _rows(path: Path) -> tuple[dict, ...]:
    if not path.is_file():
        return ()
    return tuple(
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    )


def _average(values: Iterable[float]) -> str:
    items = list(values)
    return "—" if not items else f"{mean(items):.4f}"


def _rate(values: Iterable[bool]) -> str:
    items = list(values)
    return "—" if not items else f"{sum(items) / len(items):.2%}"


def _cost(values: Iterable[float | None]) -> str:
    items = list(values)
    if not items or any(value is None for value in items):
        return "未提供"
    return f"¥{sum(value for value in items if value is not None):.4f}"


def _usage_summary(usage_rows: tuple[dict, ...]) -> dict[str, object]:
    prompt = [row.get("prompt_tokens") for row in usage_rows]
    completion = [row.get("completion_tokens") for row in usage_rows]
    return {
        "requests": sum(int(row.get("request_count", 0)) for row in usage_rows),
        "prompt_tokens": (
            None if any(value is None for value in prompt) else sum(prompt)
        ),
        "completion_tokens": (
            None if any(value is None for value in completion) else sum(completion)
        ),
        "retries": sum(int(row.get("retries", 0)) for row in usage_rows),
        "latency_seconds": sum(float(row.get("latency_seconds", 0.0)) for row in usage_rows),
        "cost_cny": (
            None
            if any(row.get("cost_cny") is None for row in usage_rows)
            else sum(float(row["cost_cny"]) for row in usage_rows)
        ),
    }


def render_context_mvp_report(
    run_root: Path,
    *,
    expected: int = 12,
    chat_limit: int = 140,
    title: str = "LongMemEval 任务—环境信息辅助经验集合选择 MVP",
) -> str:
    rows = _rows(run_root / "results.jsonl")
    usage = _rows(run_root / "usage.jsonl")
    embedding_usage = _rows(run_root / "embedding_usage.jsonl")
    failures = _rows(run_root / "failures.jsonl")
    completed_ids = {str(row["task_id"]) for row in rows}
    unresolved_failures = [
        row for row in failures if str(row.get("task_id")) not in completed_ids
    ]
    by_method = {
        method: [row["methods"][method] for row in rows if method in row.get("methods", {})]
        for method in METHODS
    }
    without = by_method["set_without_context"]
    with_context = by_method["set_with_context"]
    paired = list(zip(without, with_context, strict=False))
    set_changed = [
        tuple(left["selected_memory_ids"]) != tuple(right["selected_memory_ids"])
        for left, right in paired
    ]
    beneficial = sum(
        not bool(left["metrics"]["judge_correct"])
        and bool(right["metrics"]["judge_correct"])
        for left, right in paired
    )
    harmful = sum(
        bool(left["metrics"]["judge_correct"])
        and not bool(right["metrics"]["judge_correct"])
        for left, right in paired
    )
    same_judge = sum(
        bool(left["metrics"]["judge_correct"])
        == bool(right["metrics"]["judge_correct"])
        for left, right in paired
    )
    same_judge_f1_changed = sum(
        bool(left["metrics"]["judge_correct"])
        == bool(right["metrics"]["judge_correct"])
        and abs(
            float(left["metrics"]["answer_f1"])
            - float(right["metrics"]["answer_f1"])
        )
        > 1e-12
        for left, right in paired
    )
    candidate_hits = [
        row["candidate_diagnostic"].get("candidate_hit_at_12") for row in rows
    ]
    candidate_hits = [value for value in candidate_hits if value is not None]
    usage_by_role: dict[str, list[dict]] = {}
    for record in usage:
        usage_by_role.setdefault(str(record.get("role", "unknown")), []).append(record)
    cache_reader = [
        bool(row["methods"][method]["reader"].get("cached"))
        for row in rows
        for method in METHODS
    ]
    cache_judge = [
        bool(row["methods"][method]["judge"].get("cached"))
        for row in rows
        for method in METHODS
    ]
    selection_sizes = Counter(
        "empty" if not method["selected_memory_ids"] else
        "single" if len(method["selected_memory_ids"]) == 1 else "multiple"
        for method in (*without, *with_context)
    )
    total_selections = sum(selection_sizes.values())
    contribution_expected = sum(
        len(method["selected_memory_ids"]) for method in (*without, *with_context)
    )
    contribution_declared = sum(
        len(method.get("selection", {}).get("unique_contributions", ()))
        for method in (*without, *with_context)
    )
    smaller_with_context = sum(
        len(right["selected_memory_ids"]) < len(left["selected_memory_ids"])
        for left, right in paired
    )
    same_size_with_context = sum(
        len(right["selected_memory_ids"]) == len(left["selected_memory_ids"])
        for left, right in paired
    )
    larger_with_context = sum(
        len(right["selected_memory_ids"]) > len(left["selected_memory_ids"])
        for left, right in paired
    )

    lines = [
        f"# {title}",
        "",
        "## 当前进度",
        "",
        f"- 已完成题数：{len(rows)} / {expected}",
        f"- 未补齐失败题：{len(unresolved_failures)}",
        f"- Candidate Hit@12：{_rate(bool(value) for value in candidate_hits)}",
        f"- 无环境与有环境集合变化率：{_rate(set_changed)}",
        f"- 错误变正确：{beneficial}",
        f"- 正确变错误：{harmful}",
        f"- Judge 结果不变：{same_judge}",
        f"- Judge 不变但 F1 变化：{same_judge_f1_changed}",
        "",
        "## 四条件结果",
        "",
        "| 条件 | N | Judge Accuracy | Answer F1 | 平均经验数 | 平均经验 token | Reader 缓存命中 | Judge 缓存命中 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for method in METHODS:
        values = by_method[method]
        lines.append(
            "| "
            + " | ".join(
                (
                    METHOD_NAMES[method],
                    str(len(values)),
                    _average(float(value["metrics"]["judge_correct"]) for value in values),
                    _average(float(value["metrics"]["answer_f1"]) for value in values),
                    _average(float(len(value["selected_memory_ids"])) for value in values),
                    _average(float(value["selected_token_count"]) for value in values),
                    _rate(bool(value["reader"].get("cached")) for value in values),
                    _rate(bool(value["judge"].get("cached")) for value in values),
                )
            )
            + " |"
        )
    lines.extend(
        (
            "",
            "## 集合规模",
            "",
            (
                f"- 空集：{selection_sizes['empty'] / total_selections:.2%}；"
                f"单经验：{selection_sizes['single'] / total_selections:.2%}；"
                f"多经验：{selection_sizes['multiple'] / total_selections:.2%}"
                if total_selections
                else "- 尚无集合选择结果。"
            ),
            (
                f"- 独有贡献声明覆盖：{contribution_declared} / {contribution_expected} "
                f"({contribution_declared / contribution_expected:.2%})"
                if contribution_expected
                else "- 独有贡献声明覆盖：无已选经验。"
            ),
            (
                "- 有环境集合相对无环境集合："
                f"精简 {smaller_with_context} 题，不变 {same_size_with_context} 题，"
                f"扩大 {larger_with_context} 题。"
            ),
            "",
            "## 模型调用与成本",
            "",
            "| 角色 | 请求数 | Prompt tokens | Completion tokens | 重试 | 延迟（秒） | 估算费用 |",
            "|---|---:|---:|---:|---:|---:|---:|",
        )
    )
    for role in sorted(usage_by_role):
        value = _usage_summary(tuple(usage_by_role[role]))
        lines.append(
            f"| {role} | {value['requests']} | "
            f"{value['prompt_tokens'] if value['prompt_tokens'] is not None else '未提供'} | "
            f"{value['completion_tokens'] if value['completion_tokens'] is not None else '未提供'} | "
            f"{value['retries']} | {value['latency_seconds']:.2f} | "
            f"{_cost([value['cost_cny']])} |"
        )
    embedding = _usage_summary(tuple(embedding_usage))
    lines.extend(
        (
            "",
            f"- Chat API 请求总数：{sum(int(row.get('request_count', 0)) for row in usage)} / {chat_limit}",
            f"- Reader 内容缓存命中率：{_rate(cache_reader)}",
            f"- Judge 内容缓存命中率：{_rate(cache_judge)}",
            f"- Embedding 请求数：{embedding['requests']}；费用：{_cost([embedding['cost_cny']])}",
            "- Chat 费用按硅基流动当前标准输入/输出 token 单价估算；Embedding 响应未返回费用时不作推算。",
            "",
            "## 逐题对照",
            "",
            "| Task | 离线分层 | 无环境集合 | 有环境集合 | 无环境 Judge/F1 | 有环境 Judge/F1 | 变化 |",
            "|---|---|---|---|---:|---:|---|",
        )
    )
    for row in rows:
        left = row["methods"]["set_without_context"]
        right = row["methods"]["set_with_context"]
        if not left["metrics"]["judge_correct"] and right["metrics"]["judge_correct"]:
            change = "有益"
        elif left["metrics"]["judge_correct"] and not right["metrics"]["judge_correct"]:
            change = "有害"
        elif tuple(left["selected_memory_ids"]) != tuple(right["selected_memory_ids"]):
            change = "集合改变、Judge不变"
        else:
            change = "无变化"
        lines.append(
            f"| {row['task_id']} | {row['candidate_diagnostic'].get('question_type', '—')} | "
            f"{', '.join(left['selected_memory_ids']) or 'None'} | "
            f"{', '.join(right['selected_memory_ids']) or 'None'} | "
            f"{int(bool(left['metrics']['judge_correct']))}/{left['metrics']['answer_f1']:.4f} | "
            f"{int(bool(right['metrics']['judge_correct']))}/{right['metrics']['answer_f1']:.4f} | {change} |"
        )
    lines.extend(("", "## 失败任务", ""))
    if unresolved_failures:
        for failure in unresolved_failures:
            lines.append(
                f"- `{failure.get('task_id')}`：{failure.get('error_type')} — {failure.get('error')}"
            )
    else:
        lines.append("- 无未补齐失败任务。")
    return "\n".join(lines).rstrip() + "\n"


def write_context_mvp_report(
    run_root: Path,
    report_path: Path,
    *,
    expected: int = 12,
    chat_limit: int = 140,
    title: str = "LongMemEval 任务—环境信息辅助经验集合选择 MVP",
) -> Path:
    report_path.parent.mkdir(parents=True, exist_ok=True)
    content = render_context_mvp_report(
        run_root,
        expected=expected,
        chat_limit=chat_limit,
        title=title,
    )
    with NamedTemporaryFile(
        "w", encoding="utf-8", dir=report_path.parent, delete=False
    ) as output:
        output.write(content)
        temporary = Path(output.name)
    os.replace(temporary, report_path)
    return report_path


__all__ = ["METHODS", "METHOD_NAMES", "render_context_mvp_report", "write_context_mvp_report"]
