from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from statistics import mean
from tempfile import NamedTemporaryFile
from typing import Iterable, Mapping


SELECTORS = ("set_without_context", "set_with_context")
METHOD_NAMES = {
    "hybrid_top4": "Top-4",
    "set_without_context": "无 Context Selector",
    "set_with_context": "有 Context Selector",
}
PRIMARY_ORDER = (
    "召回失败",
    "过度压缩",
    "选择漏证据",
    "选择充分但 Reader 失败",
    "有益重排",
    "成功压缩",
    "未归入六类",
)


def load_rows(path: Path) -> tuple[dict, ...]:
    return tuple(
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    )


def _reference(row: Mapping[str, object], level: str) -> set[str]:
    diagnostic = row["candidate_diagnostic"]
    assert isinstance(diagnostic, Mapping)
    if level == "official":
        level = "turn" if diagnostic.get("reference_turn_ids") else "session"
    key = "reference_turn_ids" if level == "turn" else "reference_session_ids"
    return {str(value) for value in diagnostic.get(key, ())}


def _bundle_sources(bundle: Mapping[str, object], level: str) -> set[str]:
    key = "source_turn_ids" if level == "turn" else "source_session_ids"
    return {str(value) for value in bundle.get(key, ())}


def _selected_ids(row: Mapping[str, object], method: str) -> tuple[str, ...]:
    methods = row["methods"]
    assert isinstance(methods, Mapping)
    value = methods[method]
    assert isinstance(value, Mapping)
    return tuple(str(item) for item in value.get("selected_memory_ids", ()))


def _covered_evidence(
    row: Mapping[str, object], method: str, level: str
) -> set[str]:
    actual_level = (
        "turn" if _reference(row, "turn") else "session"
    ) if level == "official" else level
    pool = row["candidate_pool"]
    assert isinstance(pool, Mapping)
    candidates = pool.get("candidates", ())
    assert isinstance(candidates, Iterable)
    selected = set(_selected_ids(row, method))
    covered: set[str] = set()
    for bundle in candidates:
        assert isinstance(bundle, Mapping)
        if str(bundle.get("memory_id")) in selected:
            covered.update(_bundle_sources(bundle, actual_level))
    return covered & _reference(row, level)


def _candidate_coverage(row: Mapping[str, object], level: str) -> set[str]:
    actual_level = (
        "turn" if _reference(row, "turn") else "session"
    ) if level == "official" else level
    pool = row["candidate_pool"]
    assert isinstance(pool, Mapping)
    candidates = pool.get("candidates", ())
    assert isinstance(candidates, Iterable)
    covered: set[str] = set()
    for bundle in candidates:
        assert isinstance(bundle, Mapping)
        covered.update(_bundle_sources(bundle, actual_level))
    return covered & _reference(row, level)


def _recall(covered: set[str], reference: set[str]) -> float | None:
    return None if not reference else len(covered) / len(reference)


def _method_recall(
    row: Mapping[str, object], method: str, level: str
) -> float | None:
    return _recall(_covered_evidence(row, method, level), _reference(row, level))


def _candidate_recall(row: Mapping[str, object], level: str) -> float | None:
    return _recall(_candidate_coverage(row, level), _reference(row, level))


def _correct(row: Mapping[str, object], method: str) -> bool:
    methods = row["methods"]
    assert isinstance(methods, Mapping)
    value = methods[method]
    assert isinstance(value, Mapping)
    metrics = value["metrics"]
    assert isinstance(metrics, Mapping)
    return bool(metrics.get("judge_correct"))


def _primary_category(row: Mapping[str, object], selector: str) -> str:
    candidate_recall = _candidate_recall(row, "official")
    selected_recall = _method_recall(row, selector, "official")
    top4_correct = _correct(row, "hybrid_top4")
    selected_correct = _correct(row, selector)
    dropped = _covered_evidence(row, "hybrid_top4", "official") - _covered_evidence(
        row, selector, "official"
    )

    if candidate_recall is None or candidate_recall < 1.0:
        return "召回失败"
    if top4_correct and not selected_correct and dropped:
        return "过度压缩"
    if selected_recall is None or selected_recall < 1.0:
        return "选择漏证据"
    if not selected_correct:
        return "选择充分但 Reader 失败"
    if not top4_correct:
        return "有益重排"
    if len(_selected_ids(row, selector)) < len(
        _selected_ids(row, "hybrid_top4")
    ):
        return "成功压缩"
    return "未归入六类"


def _tag_values(row: Mapping[str, object], selector: str) -> dict[str, bool]:
    top4_correct = _correct(row, "hybrid_top4")
    selected_correct = _correct(row, selector)
    dropped = _covered_evidence(row, "hybrid_top4", "official") - _covered_evidence(
        row, selector, "official"
    )
    return {
        "成功压缩": (
            selected_correct
            and len(_selected_ids(row, selector))
            < len(_selected_ids(row, "hybrid_top4"))
        ),
        "过度压缩": top4_correct and not selected_correct and bool(dropped),
        "有益重排": not top4_correct and selected_correct,
    }


def _coverage_summary(
    rows: tuple[dict, ...], source: str, level: str
) -> dict[str, float | int]:
    values = []
    for row in rows:
        value = (
            _candidate_recall(row, level)
            if source == "candidate_at_12"
            else _method_recall(row, source, level)
        )
        if value is not None:
            values.append(value)
    return {
        "n": len(values),
        "mean_recall": mean(values) if values else 0.0,
        "any_hit": sum(value > 0.0 for value in values),
        "full_coverage": sum(value == 1.0 for value in values),
        "no_hit": sum(value == 0.0 for value in values),
        "partial_coverage": sum(0.0 < value < 1.0 for value in values),
    }


def analyze(rows: tuple[dict, ...]) -> dict[str, object]:
    coverage = {
        level: {
            source: _coverage_summary(rows, source, level)
            for source in (
                "candidate_at_12",
                "hybrid_top4",
                "set_without_context",
                "set_with_context",
            )
        }
        for level in ("official", "turn", "session")
    }
    selectors: dict[str, object] = {}
    per_task = []
    for selector in SELECTORS:
        primary = Counter(_primary_category(row, selector) for row in rows)
        tags = Counter()
        top4_correct_selector_wrong = []
        for row in rows:
            for tag, enabled in _tag_values(row, selector).items():
                tags[tag] += int(enabled)
            if _correct(row, "hybrid_top4") and not _correct(row, selector):
                top4_covered = _covered_evidence(row, "hybrid_top4", "official")
                selected_covered = _covered_evidence(row, selector, "official")
                dropped = sorted(top4_covered - selected_covered)
                top4_correct_selector_wrong.append(
                    {
                        "task_id": str(row["task_id"]),
                        "top4_recall": _method_recall(row, "hybrid_top4", "official"),
                        "selector_recall": _method_recall(row, selector, "official"),
                        "dropped_official_evidence": dropped,
                        "deleted_evidence": bool(dropped),
                        "recall_decreased": (
                            (_method_recall(row, selector, "official") or 0.0)
                            < (_method_recall(row, "hybrid_top4", "official") or 0.0)
                        ),
                    }
                )
        selectors[selector] = {
            "primary_counts": {name: primary[name] for name in PRIMARY_ORDER},
            "tag_counts": dict(tags),
            "top4_correct_selector_wrong": top4_correct_selector_wrong,
            "top4_correct_selector_wrong_count": len(top4_correct_selector_wrong),
            "deleted_evidence_count": sum(
                item["deleted_evidence"] for item in top4_correct_selector_wrong
            ),
            "recall_decreased_count": sum(
                item["recall_decreased"] for item in top4_correct_selector_wrong
            ),
        }

    for row in rows:
        diagnostic = row["candidate_diagnostic"]
        assert isinstance(diagnostic, Mapping)
        per_task.append(
            {
                "task_id": str(row["task_id"]),
                "question_type": str(diagnostic.get("question_type", "")),
                "candidate_recall": _candidate_recall(row, "official"),
                "top4_recall": _method_recall(row, "hybrid_top4", "official"),
                "top4_correct": _correct(row, "hybrid_top4"),
                "without_context_recall": _method_recall(
                    row, "set_without_context", "official"
                ),
                "without_context_correct": _correct(row, "set_without_context"),
                "without_context_category": _primary_category(
                    row, "set_without_context"
                ),
                "with_context_recall": _method_recall(
                    row, "set_with_context", "official"
                ),
                "with_context_correct": _correct(row, "set_with_context"),
                "with_context_category": _primary_category(
                    row, "set_with_context"
                ),
            }
        )
    return {"task_count": len(rows), "coverage": coverage, "selectors": selectors, "per_task": per_task}


def _pct(value: float) -> str:
    return f"{value:.2%}"


def _recall_text(value: float | None) -> str:
    return "—" if value is None else f"{value:.2f}"


def render_report(analysis: Mapping[str, object], *, source: Path) -> str:
    n = int(analysis["task_count"])
    coverage = analysis["coverage"]
    selectors = analysis["selectors"]
    per_task = analysis["per_task"]
    assert isinstance(coverage, Mapping)
    assert isinstance(selectors, Mapping)
    assert isinstance(per_task, list)

    lines = [
        "# LongMemEval Selection Failure Decomposition",
        "",
        f"- 数据：已有 dev48 完整结果（{n} 题）",
        f"- 来源：`{source.as_posix()}`",
        "- 本报告只做本地离线统计，未发起模型或 embedding 请求。",
        "- 主口径与运行器一致：有 turn evidence 时按 turn 计算，否则回退到 session evidence；另列纯 turn/session 敏感性对照。",
        "- 多证据题中，Candidate@12 未覆盖全部官方 evidence 即记为召回失败；同时单列零命中与部分命中。",
        "",
        "## Evidence Recall",
        "",
        "| 集合 | Official Evidence Recall | 任一命中 | 完整覆盖 | 零命中 | 部分覆盖 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    official = coverage["official"]
    assert isinstance(official, Mapping)
    for source_key, name in (
        ("candidate_at_12", "Candidate@12"),
        ("hybrid_top4", "Top-4"),
        ("set_without_context", "无 Context Selected"),
        ("set_with_context", "Context Selected"),
    ):
        value = official[source_key]
        assert isinstance(value, Mapping)
        lines.append(
            f"| {name} | {_pct(float(value['mean_recall']))} | "
            f"{value['any_hit']}/{value['n']} ({_pct(int(value['any_hit']) / int(value['n']))}) | "
            f"{value['full_coverage']}/{value['n']} ({_pct(int(value['full_coverage']) / int(value['n']))}) | "
            f"{value['no_hit']} | {value['partial_coverage']} |"
        )
    lines.extend(
        (
            "",
            "### Turn/session sensitivity",
            "",
            "| 集合 | Turn Evidence Recall (N=45) | Turn 完整覆盖 | Session Evidence Recall (N=48) | Session 完整覆盖 |",
            "|---|---:|---:|---:|---:|",
        )
    )
    turn = coverage["turn"]
    session = coverage["session"]
    assert isinstance(turn, Mapping) and isinstance(session, Mapping)
    for source_key, name in (
        ("candidate_at_12", "Candidate@12"),
        ("hybrid_top4", "Top-4"),
        ("set_without_context", "无 Context Selected"),
        ("set_with_context", "Context Selected"),
    ):
        turn_value = turn[source_key]
        session_value = session[source_key]
        assert isinstance(turn_value, Mapping) and isinstance(session_value, Mapping)
        lines.append(
            f"| {name} | {_pct(float(turn_value['mean_recall']))} | "
            f"{turn_value['full_coverage']}/{turn_value['n']} ({_pct(int(turn_value['full_coverage']) / int(turn_value['n']))}) | "
            f"{_pct(float(session_value['mean_recall']))} | "
            f"{session_value['full_coverage']}/{session_value['n']} ({_pct(int(session_value['full_coverage']) / int(session_value['n']))}) |"
        )

    lines.extend(("", "## 每题唯一主类别", ""))
    lines.extend(
        (
            "优先级为：召回失败 → 过度压缩 → 选择漏证据 → 选择充分但 Reader 失败 → 有益重排 → 成功压缩。",
            "这样每题只计一次；成功压缩、过度压缩、有益重排另在下一节按定义独立计数。",
            "",
            "| 主类别 | 无 Context | 有 Context |",
            "|---|---:|---:|",
        )
    )
    for category in PRIMARY_ORDER:
        left = selectors["set_without_context"]
        right = selectors["set_with_context"]
        assert isinstance(left, Mapping) and isinstance(right, Mapping)
        left_counts = left["primary_counts"]
        right_counts = right["primary_counts"]
        assert isinstance(left_counts, Mapping) and isinstance(right_counts, Mapping)
        lines.append(
            f"| {category} | {left_counts[category]} ({_pct(int(left_counts[category]) / n)}) | "
            f"{right_counts[category]} ({_pct(int(right_counts[category]) / n)}) |"
        )

    lines.extend(
        (
            "",
            "## 结果变化标签",
            "",
            "| 标签 | 无 Context | 有 Context |",
            "|---|---:|---:|",
        )
    )
    for tag in ("成功压缩", "过度压缩", "有益重排"):
        left = selectors["set_without_context"]
        right = selectors["set_with_context"]
        assert isinstance(left, Mapping) and isinstance(right, Mapping)
        left_tags = left["tag_counts"]
        right_tags = right["tag_counts"]
        assert isinstance(left_tags, Mapping) and isinstance(right_tags, Mapping)
        lines.append(f"| {tag} | {left_tags.get(tag, 0)} | {right_tags.get(tag, 0)} |")

    lines.extend(("", "## Top-4 正确、Selector 错误专项审计", ""))
    for selector in SELECTORS:
        value = selectors[selector]
        assert isinstance(value, Mapping)
        total = int(value["top4_correct_selector_wrong_count"])
        deleted = int(value["deleted_evidence_count"])
        decreased = int(value["recall_decreased_count"])
        lines.extend(
            (
                f"### {METHOD_NAMES[selector]}",
                "",
                f"- Top-4 正确、Selector 错误：{total} 题。",
                f"- Selector 最终集合删掉了 Top-4 已覆盖的官方 evidence：{deleted}/{total if total else 0}"
                + (f"（{_pct(deleted / total)}）。" if total else "。"),
                f"- 删除后官方 evidence recall 实际下降：{decreased}/{total if total else 0}"
                + (f"（{_pct(decreased / total)}）。" if total else "。"),
                "",
                "| Task | Top-4 recall | Selector recall | 被删官方 evidence |",
                "|---|---:|---:|---|",
            )
        )
        cases = value["top4_correct_selector_wrong"]
        assert isinstance(cases, list)
        if not cases:
            lines.append("| — | — | — | — |")
        for case in cases:
            dropped = ", ".join(case["dropped_official_evidence"]) or "None"
            lines.append(
                f"| {case['task_id']} | {_recall_text(case['top4_recall'])} | "
                f"{_recall_text(case['selector_recall'])} | {dropped} |"
            )

    lines.extend(
        (
            "",
            "## 逐题分解",
            "",
            "| Task | 类型 | C@12 R | Top-4 R/J | 无 Context R/J/类别 | 有 Context R/J/类别 |",
            "|---|---|---:|---:|---|---|",
        )
    )
    for row in per_task:
        lines.append(
            f"| {row['task_id']} | {row['question_type']} | {_recall_text(row['candidate_recall'])} | "
            f"{_recall_text(row['top4_recall'])}/{'✓' if row['top4_correct'] else '✗'} | "
            f"{_recall_text(row['without_context_recall'])}/{'✓' if row['without_context_correct'] else '✗'}/"
            f"{row['without_context_category']} | "
            f"{_recall_text(row['with_context_recall'])}/{'✓' if row['with_context_correct'] else '✗'}/"
            f"{row['with_context_category']} |"
        )
    lines.extend(
        (
            "",
            "## 解释边界",
            "",
            "- “删掉官方 evidence”是可观测的集合差异，不单独证明该删除是错误发生的唯一因果原因。",
            "- “选择充分但 Reader 失败”表示官方 evidence 全部进入最终集合而 Judge 仍判错；它把主要瓶颈定位到选择之后，但不区分 Reader 推理、答案表达或 Judge 误判。",
            "- 成功压缩与有益重排可以同时成立；唯一主类别按上文优先级只保留一个，结果变化标签保留两者各自的定义计数。",
            "",
        )
    )
    return "\n".join(lines)


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, delete=False, newline="\n"
    ) as handle:
        handle.write(text)
        temporary = Path(handle.name)
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Offline Selection Failure Decomposition for LongMemEval dev48."
    )
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    rows = load_rows(args.results)
    analysis = analyze(rows)
    _atomic_write(args.report, render_report(analysis, source=args.results))
    if args.json is not None:
        _atomic_write(
            args.json,
            json.dumps(analysis, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
