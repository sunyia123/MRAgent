from __future__ import annotations

from collections import Counter
from statistics import mean
from typing import Mapping, Sequence


METHOD_ORDER = (
    "no_history",
    "hybrid_top1",
    "hybrid_top2",
    "token_matched_prefix",
    "hybrid_top4",
    "set_without_context",
    "set_with_context",
)
METHOD_NAMES = {
    "no_history": "无历史经验",
    "hybrid_top1": "混合检索 Top-1",
    "hybrid_top2": "混合检索 Top-2",
    "token_matched_prefix": "逐题 token 匹配前缀",
    "hybrid_top4": "混合检索 Top-4",
    "set_without_context": "无 Context 集合选择",
    "set_with_context": "Context 集合选择",
}


def _average(values: Sequence[float]) -> float:
    return mean(values) if values else 0.0


def summarize_dev60(rows: Sequence[Mapping[str, object]]) -> dict[str, object]:
    methods: dict[str, object] = {}
    for method in METHOD_ORDER:
        values = [row["methods"][method] for row in rows]
        methods[method] = {
            "n": len(values),
            "accuracy": _average(
                [float(value["judge_correct"]) for value in values]
            ),
            "answer_f1": _average([float(value["answer_f1"]) for value in values]),
            "selected_items": _average(
                [float(value["selected_items"]) for value in values]
            ),
            "selected_tokens": _average(
                [float(value["selected_tokens"]) for value in values]
            ),
            "parent_evidence_recall": _average(
                [
                    float(value["parent_evidence_recall"])
                    for value in values
                    if value["parent_evidence_recall"] is not None
                ]
            ),
            "visible_evidence_recall": _average(
                [
                    float(value["visible_evidence_recall"])
                    for value in values
                    if value["visible_evidence_recall"] is not None
                ]
            ),
            "citation_recall": _average(
                [
                    float(value["citation_recall"])
                    for value in values
                    if value["citation_recall"] is not None
                ]
            ),
        }

    failure_layers = Counter()
    by_type: dict[str, Counter] = {}
    for row in rows:
        candidate = row.get("candidate_evidence_recall")
        selected = row["methods"]["set_with_context"]
        parent = selected["parent_evidence_recall"]
        visible = selected["visible_evidence_recall"]
        correct = bool(selected["judge_correct"])
        if candidate is None or float(candidate) < 1.0:
            layer = "candidate_incomplete"
        elif parent is None or float(parent) < 1.0:
            layer = "selection_incomplete"
        elif visible is None or float(visible) < 1.0:
            layer = "visible_evidence_incomplete"
        elif not correct:
            layer = "reader_or_evaluation_failure"
        else:
            layer = "success"
        failure_layers[layer] += 1
        by_type.setdefault(str(row["question_type"]), Counter())[layer] += 1

    upper_bounds = [
        row["official_evidence_upper_bound"]
        for row in rows
        if row.get("official_evidence_upper_bound") is not None
    ]
    return {
        "task_count": len(rows),
        "methods": methods,
        "failure_layers": dict(failure_layers),
        "failure_layers_by_question_type": {
            key: dict(value) for key, value in sorted(by_type.items())
        },
        "official_evidence_upper_bound": {
            "n": len(upper_bounds),
            "accuracy": _average(
                [float(value["judge_correct"]) for value in upper_bounds]
            ),
            "answer_f1": _average(
                [float(value["answer_f1"]) for value in upper_bounds]
            ),
            "recovered": sum(
                bool(value["judge_correct"]) for value in upper_bounds
            ),
        },
    }


def render_dev60_report(
    rows: Sequence[Mapping[str, object]], summary: Mapping[str, object]
) -> str:
    methods = summary["methods"]
    failure = summary["failure_layers"]
    upper = summary["official_evidence_upper_bound"]
    lines = [
        "# LongMemEval 开发集集合选择与执行误差分解",
        "",
        f"- 分析集：dev12 + dev48，共 {summary['task_count']} 题；旧 raw rows 仅通过来源索引引用。",
        "- 官方 evidence 仅在所有在线回答完成后用于离线统计与 evidence 上界。",
        "- Evidence 主口径：有 turn evidence 时按 turn，否则回退 session。",
        "",
        "## 质量—上下文成本",
        "",
        "| 条件 | N | Accuracy | F1 | 经验数 | tokens | Parent R | Visible R | Citation R |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for method in METHOD_ORDER:
        value = methods[method]
        lines.append(
            f"| {METHOD_NAMES[method]} | {value['n']} | {value['accuracy']:.4f} | "
            f"{value['answer_f1']:.4f} | {value['selected_items']:.2f} | "
            f"{value['selected_tokens']:.2f} | {value['parent_evidence_recall']:.4f} | "
            f"{value['visible_evidence_recall']:.4f} | {value['citation_recall']:.4f} |"
        )
    lines.extend(
        (
            "",
            "## Candidate → Selection → Visible Evidence → Reader",
            "",
            "| 层级 | 题数 | 比例 |",
            "|---|---:|---:|",
        )
    )
    labels = {
        "candidate_incomplete": "Candidate@12 未完整召回",
        "selection_incomplete": "Candidate 完整、Selector 未完整保留",
        "visible_evidence_incomplete": "父经验完整、Reader 可见 evidence 不完整",
        "reader_or_evaluation_failure": "可见 evidence 完整、Reader/Judge 仍失败",
        "success": "可见 evidence 完整且回答正确",
    }
    total = int(summary["task_count"])
    for key in labels:
        count = int(failure.get(key, 0))
        lines.append(f"| {labels[key]} | {count} | {count / total:.2%} |")
    lines.extend(
        (
            "",
            "## 官方 evidence Reader 上界",
            "",
            f"- 触发任务：{upper['n']}。",
            f"- 上界 Accuracy：{upper['accuracy']:.4f}；F1：{upper['answer_f1']:.4f}。",
            f"- 从完整集合错误恢复为正确：{upper['recovered']} 题。",
            "",
            "## 分题型失败层级",
            "",
            "| 题型 | Candidate | Selection | Visible | Reader/Judge | Success |",
            "|---|---:|---:|---:|---:|---:|",
        )
    )
    by_type = summary["failure_layers_by_question_type"]
    for question_type, value in by_type.items():
        lines.append(
            f"| {question_type} | {value.get('candidate_incomplete', 0)} | "
            f"{value.get('selection_incomplete', 0)} | "
            f"{value.get('visible_evidence_incomplete', 0)} | "
            f"{value.get('reader_or_evaluation_failure', 0)} | "
            f"{value.get('success', 0)} |"
        )
    lines.extend(
        (
            "",
            "## 逐题索引",
            "",
            "| Task | 类型 | Candidate R | Top-2 J/F1 | Token-match J/F1 | Top-4 J/F1 | Context J/F1 |",
            "|---|---|---:|---:|---:|---:|---:|",
        )
    )
    for row in rows:
        methods_for_task = row["methods"]
        lines.append(
            f"| {row['task_id']} | {row['question_type']} | "
            f"{row['candidate_evidence_recall'] if row['candidate_evidence_recall'] is not None else '—'} | "
            f"{int(methods_for_task['hybrid_top2']['judge_correct'])}/{methods_for_task['hybrid_top2']['answer_f1']:.4f} | "
            f"{int(methods_for_task['token_matched_prefix']['judge_correct'])}/{methods_for_task['token_matched_prefix']['answer_f1']:.4f} | "
            f"{int(methods_for_task['hybrid_top4']['judge_correct'])}/{methods_for_task['hybrid_top4']['answer_f1']:.4f} | "
            f"{int(methods_for_task['set_with_context']['judge_correct'])}/{methods_for_task['set_with_context']['answer_f1']:.4f} |"
        )
    lines.append("")
    return "\n".join(lines)
