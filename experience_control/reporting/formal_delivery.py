from __future__ import annotations

from pathlib import Path
from statistics import mean
from typing import Any, Mapping, Sequence

from experience_control.reporting.api_cost import write_api_cost_report
from experience_control.reporting.contextual_longmemeval import (
    _atomic_markdown,
    write_longmemeval_contextual_report,
)
from experience_control.reporting.cross_dataset import write_cross_dataset_report
from experience_control.reporting.locomo_conditional_rules import (
    write_locomo_conditional_report,
)
from experience_control.reporting.relation_attribution import (
    write_relation_attribution_report,
)
from experiments.ablation_registry import LONGMEMEVAL_CONDITIONS
from experiments.scientific_common import (
    ROOT,
    jsonl_rows,
    longmemeval_formal_output_root,
    relation_attribution_output_root,
)


LONGMEMEVAL_REPORT = (
    ROOT / "reports" / "LongMemEval_任务环境条件化经验集合选择_正式结果.md"
)
ATTRIBUTION_REPORT = (
    ROOT / "reports" / "LongMemEval_经验成员关系归因与受控重放_正式结果.md"
)
LOCOMO_REPORT = (
    ROOT / "reports" / "LoCoMo_条件化经验使用规则与选择性迁移_正式结果.md"
)
CROSS_DATASET_REPORT = ROOT / "reports" / "跨数据集方法与消融总结.md"
COST_REPORT = ROOT / "reports" / "API成本与上下文压缩总结.md"
CASE_REPORT = ROOT / "reports" / "典型案例与失败类型.md"


def locomo_formal_output_root(commit: str) -> Path:
    return (
        ROOT
        / "runs"
        / "scientific"
        / "locomo_conditional_rules"
        / commit
        / "main_test"
    )


def formal_cost_roots(commit: str) -> tuple[tuple[str, Path], ...]:
    return (
        ("LongMemEval 开发集经验选择", longmemeval_formal_output_root(commit, "dev60")),
        ("LongMemEval 主测试经验选择", longmemeval_formal_output_root(commit, "test440")),
        ("LongMemEval 成员关系归因", relation_attribution_output_root(commit)),
        (
            "LongMemEval 开发集成员关系归因",
            ROOT / "runs" / "scientific" / "relation_attribution_development" / commit,
        ),
        (
            "LoCoMo 开发集条件化规则",
            ROOT
            / "runs"
            / "scientific"
            / "locomo_conditional_rules"
            / commit
            / "development",
        ),
        ("LoCoMo 条件化规则", locomo_formal_output_root(commit)),
        (
            "MRAgent 开发集用户轮次",
            ROOT / "runs" / "scientific" / "mragent_baseline" / commit / "dev60" / "user_only",
        ),
        (
            "MRAgent 开发集完整轮次",
            ROOT / "runs" / "scientific" / "mragent_baseline" / commit / "dev60" / "full",
        ),
        (
            "MRAgent 主测试用户轮次",
            ROOT / "runs" / "scientific" / "mragent_baseline" / commit / "test440" / "user_only",
        ),
        (
            "MRAgent 主测试完整轮次",
            ROOT / "runs" / "scientific" / "mragent_baseline" / commit / "test440" / "full",
        ),
    )


def _formal_rows(
    root: Path,
    *,
    protocol: str,
    commit: str,
    id_field: str,
    expected: int | None = None,
) -> tuple[dict[str, Any], ...]:
    rows = tuple(
        row
        for row in jsonl_rows(root / "results.jsonl")
        if row.get("status") == "complete" and row.get("protocol") == protocol
    )
    identifiers = {str(row[id_field]) for row in rows}
    if expected is not None and (len(rows) != expected or len(identifiers) != expected):
        raise RuntimeError(
            f"formal report requires {expected} unique {id_field} rows at {root}"
        )
    if not rows:
        raise RuntimeError(f"formal report has no complete rows at {root}")
    if {str(row.get("git_commit")) for row in rows} != {commit}:
        raise ValueError(f"formal report cannot mix commits at {root}")
    if len({str(row.get("config_hash")) for row in rows}) != 1:
        raise ValueError(f"formal report cannot mix configurations at {root}")
    unresolved = [
        row
        for row in jsonl_rows(root / "failures.jsonl")
        if str(row.get(id_field)) not in identifiers
    ]
    if unresolved:
        raise RuntimeError(f"formal report has {len(unresolved)} unresolved failures at {root}")
    return rows


def _compression_lines(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    lines = [
        "## LongMemEval 主测试质量与上下文压缩",
        "",
        "| 实验设计 | N | Accuracy | Answer F1 | 平均经验数 | 平均经验 token | Reader 缓存命中率 | Judge 缓存命中率 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for condition in LONGMEMEVAL_CONDITIONS:
        values = [
            row["methods"][condition.condition_id]
            for row in rows
            if condition.condition_id in row.get("methods", {})
        ]
        if not values:
            continue
        lines.append(
            f"| {condition.display_name} | {len(values)} | "
            f"{mean(float(value['judge']['correct']) for value in values):.4f} | "
            f"{mean(float(value['metrics']['answer_f1']) for value in values):.4f} | "
            f"{mean(len(value['selected_memory_ids']) for value in values):.4f} | "
            f"{mean(float(value['selected_token_count']) for value in values):.2f} | "
            f"{mean(float(bool(value['reader'].get('cached'))) for value in values):.4f} | "
            f"{mean(float(bool(value['judge'].get('cached'))) for value in values):.4f} |"
        )
    return lines


def _evidence_recall(method: Mapping[str, Any]) -> float | None:
    metrics = method.get("metrics", {})
    value = metrics.get("turn_evidence_recall")
    if value is None:
        value = metrics.get("session_evidence_recall")
    return None if value is None else float(value)


def _case_lines(
    selection: Sequence[Mapping[str, Any]],
    attribution: Sequence[Mapping[str, Any]],
    locomo: Sequence[Mapping[str, Any]],
) -> list[str]:
    recall_failures = []
    selection_omissions = []
    reader_failures = []
    compressed_successes = []
    over_compression = []
    beneficial_reordering = []
    for row in selection:
        task_id = str(row["task_id"])
        diagnostic = row["candidate_diagnostic"]
        top4 = row["methods"]["hybrid_top4"]
        selected = row["methods"]["contextual_set"]
        candidate_hit = diagnostic.get("candidate_hit_at_12")
        selected_recall = _evidence_recall(selected)
        top4_recall = _evidence_recall(top4)
        if candidate_hit is False:
            recall_failures.append(task_id)
        elif candidate_hit is True and selected_recall is not None and selected_recall < 1.0:
            selection_omissions.append(task_id)
        elif selected_recall == 1.0 and not selected["judge"]["correct"]:
            reader_failures.append(task_id)
        if len(selected["selected_memory_ids"]) < len(top4["selected_memory_ids"]) and selected["judge"]["correct"]:
            compressed_successes.append(task_id)
        if top4["judge"]["correct"] and not selected["judge"]["correct"]:
            omitted = (
                selected_recall is not None
                and top4_recall is not None
                and selected_recall < top4_recall
            )
            over_compression.append(f"{task_id}{'（删掉官方证据）' if omitted else ''}")
        if not top4["judge"]["correct"] and selected["judge"]["correct"]:
            beneficial_reordering.append(task_id)

    contradicted = [
        str(row["task_id"])
        for row in attribution
        if any(
            item.get("verdict") == "contradicted"
            for item in row.get("validation_evidence", ())
        )
    ]
    inconclusive = [
        str(row["task_id"])
        for row in attribution
        if any(
            item.get("verdict") == "inconclusive"
            for item in row.get("validation_evidence", ())
        )
    ]
    positive_transfer = []
    negative_transfer = []
    for row in locomo:
        baseline = row["conditions"]["no_writeback"]
        method = row["conditions"]["validated_rules"]
        matched = float(method["matched"]["judge"]["correct"]) - float(
            baseline["matched"]["judge"]["correct"]
        )
        mismatched = float(method["mismatched"]["judge"]["correct"]) - float(
            baseline["mismatched"]["judge"]["correct"]
        )
        unrelated = float(method["unrelated"]["judge"]["correct"]) - float(
            baseline["unrelated"]["judge"]["correct"]
        )
        chain_id = str(row["chain_id"])
        if matched > 0 and mismatched <= 0 and unrelated <= 0:
            positive_transfer.append(chain_id)
        if mismatched > 0 or unrelated > 0:
            negative_transfer.append(chain_id)

    categories = (
        ("召回失败", recall_failures),
        ("选择漏证据", selection_omissions),
        ("选择充分但 Reader 失败", reader_failures),
        ("成功压缩", compressed_successes),
        ("过度压缩", over_compression),
        ("有益重排", beneficial_reordering),
        ("归因被重放反驳", contradicted),
        ("归因重放不可判定", inconclusive),
        ("LoCoMo 选择性正迁移", positive_transfer),
        ("LoCoMo 条件不匹配或无关负迁移", negative_transfer),
    )
    lines = [
        "# 典型案例与失败类型",
        "",
        "本报告仅列出同一正式 commit 下的完整 LongMemEval 440/120 与 LoCoMo 8 对话结果。",
        "",
        "| 类型 | 数量 | 前 10 个任务或迁移链 |",
        "|---|---:|---|",
    ]
    for name, values in categories:
        lines.append(f"| {name} | {len(values)} | {', '.join(values[:10]) or '无'} |")
    return lines


def write_formal_paper_reports(commit: str) -> tuple[Path, ...]:
    selection_root = longmemeval_formal_output_root(commit, "test440")
    attribution_root = relation_attribution_output_root(commit)
    locomo_root = locomo_formal_output_root(commit)
    selection = _formal_rows(
        selection_root,
        protocol="longmemeval-contextual-rules-v1",
        commit=commit,
        id_field="task_id",
        expected=440,
    )
    attribution = _formal_rows(
        attribution_root,
        protocol="longmemeval-contextual-attribution-v1",
        commit=commit,
        id_field="task_id",
        expected=120,
    )
    locomo = _formal_rows(
        locomo_root,
        protocol="locomo-conditional-rules-v2",
        commit=commit,
        id_field="chain_id",
    )
    if len({str(row["conversation_id"]) for row in locomo}) != 8:
        raise RuntimeError("formal LoCoMo report requires eight unique conversations")

    write_longmemeval_contextual_report(
        output_roots=(("main_test", selection_root, 440),),
        report_path=LONGMEMEVAL_REPORT,
    )
    write_relation_attribution_report(
        output_root=attribution_root,
        report_path=ATTRIBUTION_REPORT,
        expected=120,
    )
    write_locomo_conditional_report(
        output_root=locomo_root,
        report_path=LOCOMO_REPORT,
        expected_conversations=8,
    )
    write_cross_dataset_report(
        longmemeval_root=selection_root,
        attribution_root=attribution_root,
        locomo_root=locomo_root,
        report_path=CROSS_DATASET_REPORT,
    )
    write_api_cost_report(
        roots=formal_cost_roots(commit),
        report_path=COST_REPORT,
        summary_lines=_compression_lines(selection),
    )
    _atomic_markdown(CASE_REPORT, "\n".join(_case_lines(selection, attribution, locomo)))
    return (
        LONGMEMEVAL_REPORT,
        ATTRIBUTION_REPORT,
        LOCOMO_REPORT,
        CROSS_DATASET_REPORT,
        COST_REPORT,
        CASE_REPORT,
    )


__all__ = [
    "ATTRIBUTION_REPORT",
    "CASE_REPORT",
    "COST_REPORT",
    "CROSS_DATASET_REPORT",
    "LOCOMO_REPORT",
    "LONGMEMEVAL_REPORT",
    "formal_cost_roots",
    "locomo_formal_output_root",
    "write_formal_paper_reports",
]
