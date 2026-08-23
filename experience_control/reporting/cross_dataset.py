from __future__ import annotations

from pathlib import Path
from statistics import mean

from experience_control.reporting.contextual_longmemeval import _atomic_markdown
from experiments.scientific_common import jsonl_rows


def _accuracy(rows, condition):
    return mean(bool(row["methods"][condition]["judge"]["correct"]) for row in rows)


def write_cross_dataset_report(
    *,
    longmemeval_root: Path,
    attribution_root: Path,
    locomo_root: Path,
    report_path: Path,
) -> Path:
    selection = [
        row for row in jsonl_rows(longmemeval_root / "results.jsonl")
        if row.get("status") == "complete"
        and row.get("protocol") == "longmemeval-contextual-rules-v1"
    ]
    attribution = [
        row for row in jsonl_rows(attribution_root / "results.jsonl")
        if row.get("status") == "complete"
        and row.get("protocol") == "longmemeval-contextual-attribution-v1"
    ]
    locomo = [
        row for row in jsonl_rows(locomo_root / "results.jsonl")
        if row.get("status") == "complete"
        and row.get("protocol") == "locomo-conditional-rules-v1"
    ]
    if len(selection) != 440 or len(attribution) != 120:
        raise RuntimeError("cross-dataset conclusions require complete LongMemEval 440/120 results")
    if len({row["conversation_id"] for row in locomo}) != 8:
        raise RuntimeError("cross-dataset conclusions require all eight LoCoMo test conversations")
    support = [
        bool(item["supported"])
        for row in attribution
        for item in row.get("validation_evidence", ())
    ]
    conditional_deltas = []
    selective_deltas = []
    for row in locomo:
        baseline = row["conditions"]["no_writeback"]
        method = row["conditions"]["conditional_rules"]
        matched = float(method["matched"]["judge"]["correct"]) - float(baseline["matched"]["judge"]["correct"])
        mismatched = float(method["mismatched"]["judge"]["correct"]) - float(baseline["mismatched"]["judge"]["correct"])
        unrelated = float(method["unrelated"]["judge"]["correct"]) - float(baseline["unrelated"]["judge"]["correct"])
        conditional_deltas.append(matched - mismatched)
        selective_deltas.append(matched - unrelated)
    lines = [
        "# 跨数据集消融与结论",
        "",
        "| 研究比较 | 结果差值 |",
        "|---|---:|",
        f"| 任务—环境条件化集合选择 − 混合检索前四项经验 | {_accuracy(selection, 'contextual_set') - _accuracy(selection, 'hybrid_top4'):.4f} |",
        f"| 任务—环境条件化集合选择 − 关系盲批量评分后选择 | {_accuracy(selection, 'contextual_set') - _accuracy(selection, 'relation_blind_batch'):.4f} |",
        f"| 增加关系感知集合验证 − 任务—环境条件化集合选择 | {_accuracy(selection, 'contextual_verified') - _accuracy(selection, 'contextual_set'):.4f} |",
        f"| 增加关系感知集合验证 − 相同调用次数但不分析关系 | {_accuracy(selection, 'contextual_verified') - _accuracy(selection, 'equal_call_relation_blind'):.4f} |",
        f"| 成员—关系归因受控重放支持率 | {sum(support) / len(support):.4f} |" if support else "| 成员—关系归因受控重放支持率 | — |",
        f"| LoCoMo 条件化迁移差 | {mean(conditional_deltas):.4f} |",
        f"| LoCoMo 选择性迁移差 | {mean(selective_deltas):.4f} |",
        "",
        "本报告仅在三组正式实验全部完成后生成，不混入旧逐候选结果、失败行或不同 commit 的输出。",
    ]
    _atomic_markdown(report_path, "\n".join(lines))
    return report_path


__all__ = ["write_cross_dataset_report"]
