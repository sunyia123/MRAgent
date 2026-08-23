from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
from typing import Any, Mapping, Sequence

from experience_control.reporting.contextual_longmemeval import _atomic_markdown
from experiments.ablation_registry import MECHANISM_ABLATIONS
from experiments.scientific_common import jsonl_rows


LABELS = ("helpful", "no_clear_effect", "misleading")
CONFIDENCE = {"high": 0.9, "medium": 0.65, "low": 0.4}


def _rate(values: Sequence[bool]) -> str:
    return "—" if not values else f"{sum(values) / len(values):.4f}"


def _verdict(value: Mapping[str, Any]) -> str:
    if value.get("verdict") in {"supported", "contradicted", "inconclusive"}:
        return str(value["verdict"])
    return "supported" if value.get("supported") else "contradicted"


def _member_truth(row: Mapping[str, Any]) -> dict[str, str]:
    threshold = float(
        row.get("config", {}).get("config", {}).get("effect_threshold", 0.01)
    )
    truth = {}
    for evidence in row.get("validation_evidence", ()):
        participants = tuple(evidence.get("participant_memory_ids", ()))
        if evidence.get("validation_type") != "deletion" or len(participants) != 1:
            continue
        deltas = [
            float(value)
            for key, value in evidence.get("metric_changes", {}).items()
            if key.endswith("_judge_delta")
        ]
        if not deltas:
            continue
        delta = deltas[0]
        truth[participants[0]] = (
            "helpful"
            if delta < -threshold
            else "misleading"
            if delta > threshold
            else "no_clear_effect"
        )
    return truth


def _classification(rows: Sequence[Mapping[str, Any]], condition_id: str):
    pairs = []
    confidences = []
    for row in rows:
        truth = _member_truth(row)
        review = row["review_ablations"][condition_id]["review"]
        for item in review["member_attributions"]:
            memory_id = item["memory_id"]
            if memory_id not in truth:
                continue
            pairs.append((truth[memory_id], item["label"]))
            confidences.append(
                (CONFIDENCE[item["confidence"]], truth[memory_id] == item["label"])
            )
    f1_values = []
    recalls = []
    for label in LABELS:
        tp = sum(actual == predicted == label for actual, predicted in pairs)
        fp = sum(actual != label and predicted == label for actual, predicted in pairs)
        fn = sum(actual == label and predicted != label for actual, predicted in pairs)
        support = sum(actual == label for actual, _ in pairs)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / support if support else 0.0
        f1_values.append(
            2 * precision * recall / (precision + recall)
            if precision + recall
            else 0.0
        )
        if support:
            recalls.append(recall)
    brier = (
        mean((confidence - float(correct)) ** 2 for confidence, correct in confidences)
        if confidences
        else None
    )
    return {
        "n": len(pairs),
        "macro_f1": mean(f1_values) if pairs else None,
        "balanced_accuracy": mean(recalls) if recalls else None,
        "brier": brier,
        "pairs": pairs,
    }


def _format(value: float | None) -> str:
    return "—" if value is None else f"{value:.4f}"


def _mechanism_table(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    lines = [
        "| 机制条件 | N | Judge Accuracy | Answer F1 | 平均经验数 |",
        "|---|---:|---:|---:|---:|",
    ]
    baseline = [row["formal_baselines"]["contextual_verified"] for row in rows]
    if baseline:
        lines.append(
            "| 完整任务—环境条件化选择与验证 | "
            f"{len(baseline)} | "
            f"{mean(bool(value['judge']['correct']) for value in baseline):.4f} | "
            f"{mean(float(value['metrics']['answer_f1']) for value in baseline):.4f} | "
            f"{mean(len(value['selected_memory_ids']) for value in baseline):.4f} |"
        )
    for condition in MECHANISM_ABLATIONS:
        values = [row["mechanism_ablations"][condition.condition_id] for row in rows]
        if not values:
            continue
        lines.append(
            f"| {condition.display_name} | {len(values)} | "
            f"{mean(bool(value['judge']['correct']) for value in values):.4f} | "
            f"{mean(float(value['metrics']['answer_f1']) for value in values):.4f} | "
            f"{mean(len(value['selected_memory_ids']) for value in values):.4f} |"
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


def write_relation_attribution_report(
    *, output_root: Path, report_path: Path, expected: int = 120
) -> Path:
    rows = [
        row
        for row in jsonl_rows(output_root / "results.jsonl")
        if row.get("status") == "complete"
        and row.get("protocol") == "longmemeval-contextual-attribution-v1"
    ]
    if not rows:
        _atomic_markdown(
            report_path,
            "# LongMemEval 成员—关系归因与消融\n\n尚无完整正式实验行。",
        )
        return report_path
    hashes = {row["config_hash"] for row in rows}
    commits = {row["git_commit"] for row in rows}
    if len(hashes) != 1 or len(commits) != 1:
        raise ValueError("attribution report input mixes commits or configurations")

    conditions = (
        "full_review",
        "without_reader_trace",
        "without_context_state",
        "without_relation_attribution",
        "full_without_replay",
    )
    display_names = {
        condition_id: rows[0]["review_ablations"][condition_id]["display_name"]
        for condition_id in conditions
    }
    classifications = {
        condition_id: _classification(rows, condition_id)
        for condition_id in conditions
    }
    evidence = [item for row in rows for item in row.get("validation_evidence", ())]
    relation_evidence = [
        item for item in evidence if len(item.get("participant_memory_ids", ())) >= 2
    ]
    relation_support: dict[str, list[bool]] = defaultdict(list)
    for row in rows:
        relation_types = {
            str(plan["plan_id"]): plan.get("relation_type")
            for plan in row.get("plans", ())
        }
        for item in row.get("validation_evidence", ()):
            relation_type = relation_types.get(str(item.get("validation_id")))
            if relation_type in {
                "complementary",
                "redundant",
                "replacement",
                "conflicting",
            }:
                verdict = _verdict(item)
                if verdict != "inconclusive":
                    relation_support[str(relation_type)].append(verdict == "supported")
    reviewer_cache = [
        bool(cache["cached"])
        for row in rows
        for cache in (
            row.get("review_cache"),
            *(
                value.get("cache")
                for condition_id, value in row.get("review_ablations", {}).items()
                if condition_id not in {"full_review", "full_without_replay"}
            ),
        )
        if cache and "cached" in cache
    ]
    reader_cache = [
        bool(value["reader"].get("cached"))
        for row in rows
        for value in (
            *row.get("mechanism_ablations", {}).values(),
            *row.get("interventions", ()),
        )
        if value.get("reader")
    ]
    judge_cache = [
        bool(value["judge"].get("cached"))
        for row in rows
        for value in (
            *row.get("mechanism_ablations", {}).values(),
            *row.get("interventions", ()),
        )
        if value.get("judge")
    ]
    completed_ids = {str(row["task_id"]) for row in rows}
    failures = [
        failure
        for failure in jsonl_rows(output_root / "failures.jsonl")
        if str(failure.get("task_id")) not in completed_ids
    ]
    supported_cases = [
        str(row["task_id"])
        for row in rows
        if any(_verdict(item) == "supported" for item in row.get("validation_evidence", ()))
    ]
    unsupported_cases = [
        str(row["task_id"])
        for row in rows
        if any(_verdict(item) == "contradicted" for item in row.get("validation_evidence", ()))
    ]
    failure_types = Counter(str(item.get("error_type", "unknown")) for item in failures)
    config = rows[0]["config"]
    lines = [
        "# LongMemEval 成员—关系归因与消融",
        "",
        "## 研究问题与唯一变量",
        "",
        "本实验回答环境状态、关系信息和 Reader 轨迹是否改善集合归因，以及模型归因能否得到删除、添加、替代与组合重放支持。",
        "",
        "各归因消融复用同一最终经验集和任务结果，每次只移除 Reader 轨迹、ContextState、关系归因要求或受控重放中的一项。机制消融由统一 feature flags 产生，不复制选择算法。",
        "",
        f"完成任务：{len(rows)}/{expected}  ",
        f"Git commit：`{next(iter(commits))}`  ",
        f"配置哈希：`{next(iter(hashes))}`  ",
        f"归因 manifest：`{config['audit_manifest']}`  ",
        f"Manifest 哈希：`{config['audit_manifest_hash']}`  ",
        f"模型：`{config['config']['model_id']}`，温度：`{config['config']['temperature']}`  ",
        f"Prompt 版本：`{config['prompt_versions']}`  ",
        f"概念契约：`{config['concept_contract_version']}`  ",
        f"失败记录：{len(failures)}",
        "",
        "## 机制消融",
        "",
        *_mechanism_table(rows),
        "",
        "## 成员三分类",
        "",
        "| 归因条件 | N | 宏平均 F1 | 平衡准确率 | 置信度 Brier |",
        "|---|---:|---:|---:|---:|",
    ]
    for condition_id in conditions:
        metric = classifications[condition_id]
        lines.append(
            f"| {display_names[condition_id]} | {metric['n']} | "
            f"{_format(metric['macro_f1'])} | {_format(metric['balanced_accuracy'])} | "
            f"{_format(metric['brier'])} |"
        )
    confusion = Counter(classifications["full_review"]["pairs"])
    lines.extend(
        [
            "",
            "### 完整复盘混淆矩阵",
            "",
            "| 实际 \\ 预测 | helpful | no_clear_effect | misleading |",
            "|---|---:|---:|---:|",
            *[
                f"| {actual} | "
                + " | ".join(
                    str(confusion[(actual, predicted)]) for predicted in LABELS
                )
                + " |"
                for actual in LABELS
            ],
            "",
            "## 关系与规则验证",
            "",
            "| 指标 | 累计值 |",
            "|---|---:|",
            f"| 受控重放证据数 | {len(evidence)} |",
            f"| 可判定覆盖率 | {sum(_verdict(item) != 'inconclusive' for item in evidence) / len(evidence):.4f} |" if evidence else "| 可判定覆盖率 | — |",
            f"| 总体支持率 | {_rate([_verdict(item) == 'supported' for item in evidence if _verdict(item) != 'inconclusive'])} |",
            f"| 多成员关系支持率 | {_rate([_verdict(item) == 'supported' for item in relation_evidence if _verdict(item) != 'inconclusive'])} |",
            f"| 临时规则含验证证据的任务 | {sum(bool(row['rule_update']['validation_ids']) for row in rows)} |",
            f"| 升级为已验证规则 | {sum(any(rule['status'] == 'validated' for rule in row['rule_update']['written_rules']) for row in rows)} |",
            "",
            "### 分关系类型的受控重放支持率",
            "",
            "| 关系类型 | N | 支持率 |",
            "|---|---:|---:|",
            *[
                f"| {relation_type} | {len(relation_support[relation_type])} | {_rate(relation_support[relation_type])} |"
                for relation_type in (
                    "complementary",
                    "redundant",
                    "replacement",
                    "conflicting",
                )
            ],
            "",
            "### 内容缓存",
            "",
            f"- Reader 内容缓存命中率：{_rate(reader_cache)}",
            f"- Judge 内容缓存命中率：{_rate(judge_cache)}",
            f"- Reviewer 内容缓存命中率：{_rate(reviewer_cache)}",
            "",
            "## 典型案例与失败类型",
            "",
            f"- 至少一项归因得到重放支持的任务（前 5 个）：{', '.join(supported_cases[:5]) or '无'}",
            f"- 至少一项归因未得到重放支持的任务（前 5 个）：{', '.join(unsupported_cases[:5]) or '无'}",
            f"- 未补齐失败类型：{dict(sorted(failure_types.items()))}",
            "",
            "## API 调用与成本证据",
            "",
            *_cost_table(rows),
            "",
            "上述调用全部对应机制消融、归因条件或受控重放；缓存命中的相同 Reader 集合与 Judge 答案不重复调用。",
            "",
            (
                "当前为完整 120 题正式结果，可支持复盘标签、关系声明与受控重放一致性的预注册比较。"
                if len(rows) == expected and not failures
                else "当前为累计中途结果，不作为最终论文结论。"
            ),
        ]
    )
    _atomic_markdown(report_path, "\n".join(lines))
    return report_path


__all__ = ["write_relation_attribution_report"]
