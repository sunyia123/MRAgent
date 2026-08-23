from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
from typing import Any, Mapping, Sequence

from experience_control.reporting.formal_statistics import paired_bootstrap_interval
from experience_control.reporting.contextual_longmemeval import _atomic_markdown
from experience_control.selection.token_counter import fixed_token_count
from experiments.ablation_registry import LOCOMO_CONDITIONS
from experiments.scientific_common import jsonl_rows


def _accuracy(values):
    values = list(values)
    return None if not values else sum(values) / len(values)


def _format(value: float | None) -> str:
    return "—" if value is None else f"{value:.4f}"


def _delta(row: Mapping[str, Any], condition_id: str, target: str) -> float:
    baseline = bool(row["conditions"]["no_writeback"][target]["judge"]["correct"])
    value = bool(row["conditions"][condition_id][target]["judge"]["correct"])
    return float(value) - float(baseline)


def _member_reselection(rows: Sequence[Mapping[str, Any]], condition_id: str, label: str):
    values = []
    for row in rows:
        if condition_id not in row["conditions"]:
            continue
        ids = {
            item["memory_id"]
            for item in row["source_review"]["member_attributions"]
            if item["label"] == label
        }
        if not ids:
            continue
        selected = set(row["conditions"][condition_id]["matched"]["selected_memory_ids"])
        values.extend(memory_id in selected for memory_id in ids)
    return _accuracy(values)


def _cluster_interval_table(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    lines = [
        "| 条件（相对不写回） | 条件匹配 Accuracy 差 [95% CI] | 条件化迁移差 [95% CI] | 选择性迁移差 [95% CI] |",
        "|---|---:|---:|---:|",
    ]
    for condition in LOCOMO_CONDITIONS:
        if condition.condition_id == "no_writeback":
            continue
        available = [
            row for row in rows if condition.condition_id in row["conditions"]
        ]
        clusters = [str(row["conversation_id"]) for row in available]
        method = [row["conditions"][condition.condition_id] for row in available]
        baseline = [row["conditions"]["no_writeback"] for row in available]
        matched = paired_bootstrap_interval(
            [float(value["matched"]["judge"]["correct"]) for value in method],
            [float(value["matched"]["judge"]["correct"]) for value in baseline],
            clusters=clusters,
        )
        conditional = paired_bootstrap_interval(
            [
                float(value["matched"]["judge"]["correct"])
                - float(value["mismatched"]["judge"]["correct"])
                for value in method
            ],
            [
                float(value["matched"]["judge"]["correct"])
                - float(value["mismatched"]["judge"]["correct"])
                for value in baseline
            ],
            clusters=clusters,
        )
        selective = paired_bootstrap_interval(
            [
                float(value["matched"]["judge"]["correct"])
                - float(value["unrelated"]["judge"]["correct"])
                for value in method
            ],
            [
                float(value["matched"]["judge"]["correct"])
                - float(value["unrelated"]["judge"]["correct"])
                for value in baseline
            ],
            clusters=clusters,
        )
        lines.append(
            f"| {condition.display_name} | {matched['estimate']:.4f} "
            f"[{matched['lower']:.4f}, {matched['upper']:.4f}] | "
            f"{conditional['estimate']:.4f} [{conditional['lower']:.4f}, {conditional['upper']:.4f}] | "
            f"{selective['estimate']:.4f} [{selective['lower']:.4f}, {selective['upper']:.4f}] |"
        )
    return lines


def _cost_table(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    grouped: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        for usage in row.get("api_usage", ()):
            grouped[
                (
                    str(usage.get("role", "unknown")),
                    str(usage.get("evidence_target") or "未登记"),
                )
            ].append(usage)
    lines = [
        "| 模型角色 | 论文证据职责 | 请求数 | Prompt token | Completion token | 重试 | 延迟秒 | 供应商费用（元） |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for (role, evidence_target), values in sorted(grouped.items()):
        prompts = [value.get("prompt_tokens") for value in values]
        completions = [value.get("completion_tokens") for value in values]
        costs = [value.get("cost_cny") for value in values]
        lines.append(
            f"| {role} | {evidence_target} | "
            f"{sum(int(value.get('request_count', 0)) for value in values)} | "
            f"{'—' if any(value is None for value in prompts) else sum(prompts)} | "
            f"{'—' if any(value is None for value in completions) else sum(completions)} | "
            f"{sum(int(value.get('retries', 0)) for value in values)} | "
            f"{sum(float(value.get('latency_seconds', 0)) for value in values):.2f} | "
            f"{'未提供' if any(value is None for value in costs) else f'{sum(float(value) for value in costs):.4f}'} |"
        )
    return lines


def write_locomo_conditional_report(
    *, output_root: Path, report_path: Path, expected_conversations: int
) -> Path:
    rows = [
        row
        for row in jsonl_rows(output_root / "results.jsonl")
        if row.get("status") == "complete"
        and row.get("protocol") == "locomo-conditional-rules-v2"
    ]
    conversations = {row["conversation_id"] for row in rows}
    if not rows:
        _atomic_markdown(
            report_path,
            "# LoCoMo 条件化使用规则与迁移\n\n尚无完整正式迁移链。",
        )
        return report_path
    hashes = {row["config_hash"] for row in rows}
    commits = {row["git_commit"] for row in rows}
    if len(hashes) != 1 or len(commits) != 1:
        raise ValueError("LoCoMo report input mixes commits or configurations")
    config = rows[0]["config"]
    completed_chain_ids = {str(row["chain_id"]) for row in rows}
    failures = [
        failure
        for failure in jsonl_rows(output_root / "failures.jsonl")
        if str(failure.get("chain_id")) not in completed_chain_ids
    ]
    source_rule_counts = [len(row["source_rules"]) for row in rows]
    rule_tokens = [
        fixed_token_count(json.dumps(row["source_rules"], ensure_ascii=False))
        for row in rows
    ]
    reviewer_cache = [
        bool(row["source_review_cache"]["cached"])
        for row in rows
        if row.get("source_review_cache")
    ]
    reader_cache = [
        bool(result["reader"].get("cached"))
        for row in rows
        for targets in row["conditions"].values()
        for result in targets.values()
    ]
    judge_cache = [
        bool(result["judge"].get("cached"))
        for row in rows
        for targets in row["conditions"].values()
        for result in targets.values()
    ]
    positive_cases = [
        str(row["chain_id"])
        for row in rows
        if _delta(row, "validated_rules", "matched") > 0
        and _delta(row, "validated_rules", "mismatched") <= 0
    ]
    negative_cases = [
        str(row["chain_id"])
        for row in rows
        if _delta(row, "validated_rules", "mismatched") > 0
        or _delta(row, "validated_rules", "unrelated") > 0
    ]
    failure_types = Counter(str(item.get("error_type", "unknown")) for item in failures)
    lines = [
        "# LoCoMo 条件化使用规则与迁移",
        "",
        "## 研究问题与唯一变量",
        "",
        "本实验比较共同任务反馈、逐经验数值反馈、临时规则、已验证规则、候选扩展、无条件规则与打乱绑定对条件匹配、条件不匹配和无关后续问题的选择性迁移。",
        "",
        "所有条件共享同一次源问题选择、Reader、Judge 和集合贡献复盘；唯一变化是同一复盘结果的写回形式、持久化状态或候选扩展权限。",
        "",
        f"完成对话：{len(conversations)}/{expected_conversations}  ",
        f"完成迁移链：{len(rows)}  ",
        f"Git commit：`{next(iter(commits))}`  ",
        f"配置哈希：`{next(iter(hashes))}`  ",
        f"迁移 manifest：`{config['manifest']}`  ",
        f"Manifest 哈希：`{config['manifest_hash']}`  ",
        f"模型：`{config['config']['model_id']}`，温度：`{config['config']['temperature']}`  ",
        f"Prompt 版本：`{config['prompt_versions']}`  ",
        f"失败记录：{len(failures)}",
        "",
        "| 实验设计 | 匹配 Acc/F1 | 不匹配 Acc/F1 | 无关 Acc/F1 | 条件化迁移差 | 选择性迁移差 | helpful 重选率 | misleading 再选率 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for condition in LOCOMO_CONDITIONS:
        condition_rows = [
            row for row in rows if condition.condition_id in row["conditions"]
        ]
        matched = _accuracy(
            row["conditions"][condition.condition_id]["matched"]["judge"]["correct"]
            for row in condition_rows
        )
        mismatched = _accuracy(
            row["conditions"][condition.condition_id]["mismatched"]["judge"]["correct"]
            for row in condition_rows
        )
        unrelated = _accuracy(
            row["conditions"][condition.condition_id]["unrelated"]["judge"]["correct"]
            for row in condition_rows
        )
        matched_f1 = mean(
            float(row["conditions"][condition.condition_id]["matched"]["metrics"]["answer_f1"])
            for row in condition_rows
        )
        mismatched_f1 = mean(
            float(row["conditions"][condition.condition_id]["mismatched"]["metrics"]["answer_f1"])
            for row in condition_rows
        )
        unrelated_f1 = mean(
            float(row["conditions"][condition.condition_id]["unrelated"]["metrics"]["answer_f1"])
            for row in condition_rows
        )
        conditional = mean(
            _delta(row, condition.condition_id, "matched")
            - _delta(row, condition.condition_id, "mismatched")
            for row in condition_rows
        )
        selective = mean(
            _delta(row, condition.condition_id, "matched")
            - _delta(row, condition.condition_id, "unrelated")
            for row in condition_rows
        )
        lines.append(
            f"| {condition.display_name} (n={len(condition_rows)}) | {_format(matched)} / {matched_f1:.4f} | "
            f"{_format(mismatched)} / {mismatched_f1:.4f} | {_format(unrelated)} / {unrelated_f1:.4f} | "
            f"{conditional:.4f} | {selective:.4f} | "
            f"{_format(_member_reselection(condition_rows, condition.condition_id, 'helpful'))} | "
            f"{_format(_member_reselection(condition_rows, condition.condition_id, 'misleading'))} |"
        )

    expansion_hits = [
        result["metrics"]["rule_expansion_candidate_hit"]
        for row in rows
        for result in row["conditions"]["validated_expansion"].values()
        if result["metrics"].get("rule_expansion_candidate_hit") is not None
    ]
    expansion_results = [
        result
        for row in rows
        for result in row["conditions"]["validated_expansion"].values()
    ]
    validated_combine_matches = sum(
        any(
            match["rule"]["status"] == "validated"
            and match["rule"]["action"] == "combine"
            for match in result["artifact_trace"]["matched_rules"]
        )
        for result in expansion_results
    )
    expanded_tasks = sum(
        bool(result.get("expanded_memory_ids")) for result in expansion_results
    )
    multi_member_matches = [
        any(
            len(match["rule"]["participants"]) >= 3
            for match in result["artifact_trace"]["matched_rules"]
        )
        for row in rows
        for result in row["conditions"]["validated_rules"].values()
    ]
    validation_verdicts = Counter(
        evidence["verdict"]
        for row in rows
        for evidence in row.get("validation_evidence", ())
    )
    tentative_count = sum(len(row.get("source_rules", ())) for row in rows)
    validated_count = sum(len(row.get("validated_rules", ())) for row in rows)
    lines.extend(
        [
            "",
            "## 规则复用、规模与缓存",
            "",
            f"- 规则扩展候选命中率：{_format(_accuracy(expansion_hits))}",
            f"- 匹配到已验证 combine 规则的目标任务：{validated_combine_matches}",
            f"- 实际发生候选扩展的目标任务：{expanded_tasks}",
            f"- 多成员规则匹配率：{_format(_accuracy(multi_member_matches))}",
            f"- 临时规则数：{tentative_count}",
            f"- 已验证规则数：{validated_count}",
            f"- 稀疏验证 verdict：{dict(sorted(validation_verdicts.items()))}",
            f"- 每条迁移链平均临时规则数：{mean(source_rule_counts):.4f}",
            f"- 每条迁移链平均规则文本 token：{mean(rule_tokens):.4f}",
            f"- Reader 内容缓存命中率：{_format(_accuracy(reader_cache))}",
            f"- Judge 内容缓存命中率：{_format(_accuracy(judge_cache))}",
            f"- Reviewer 内容缓存命中率：{_format(_accuracy(reviewer_cache))}",
            *(
                (
                    "",
                    "## 以 conversation 为聚类单位的 Bootstrap 区间",
                    "",
                    *_cluster_interval_table(rows),
                )
                if len(conversations) == expected_conversations and not failures
                else ()
            ),
            "",
            "## 典型案例与失败类型",
            "",
            f"- 条件匹配正迁移且未强化条件不匹配问题（前 5 条）：{', '.join(positive_cases[:5]) or '无'}",
            f"- 条件不匹配或无关问题被强化（前 5 条）：{', '.join(negative_cases[:5]) or '无'}",
            f"- 未补齐失败类型：{dict(sorted(failure_types.items()))}",
            "",
            "## API 调用与成本证据",
            "",
            *_cost_table(rows),
            "",
            "源问题的选择、Reader、Judge、Reviewer 和规则提议在所有分支间共享；分支只改变写回与本地执行策略。",
            "",
            (
                "当前覆盖完整目标对话，可支持共同反馈、条件化规则、候选扩展、持久化和打乱写回的预注册迁移比较。"
                if len(conversations) == expected_conversations
                and not failures
                and validated_combine_matches
                and expanded_tasks
                else (
                    "当前覆盖完整目标对话，但没有已验证 combine 规则实际触发候选扩展；候选扩展研究问题不能从本次结果识别，其他迁移条件仍按各自结果报告。"
                    if len(conversations) == expected_conversations and not failures
                    else "当前为累计中途结果，不作为最终论文结论。"
                )
            ),
        ]
    )
    _atomic_markdown(report_path, "\n".join(lines))
    return report_path


__all__ = ["write_locomo_conditional_report"]
