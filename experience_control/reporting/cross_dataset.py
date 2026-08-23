from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from statistics import mean
from typing import Any, Mapping, Sequence

from experience_control.reporting.contextual_longmemeval import _atomic_markdown
from experiments.scientific_common import jsonl_rows


def _verdict(value: Mapping[str, Any]) -> str:
    if value.get("verdict") in {"supported", "contradicted", "inconclusive"}:
        return str(value["verdict"])
    return "supported" if value.get("supported") else "contradicted"


def _accuracy(rows, condition):
    return mean(bool(row["methods"][condition]["judge"]["correct"]) for row in rows)


def _cost_table(
    groups: Sequence[tuple[str, Sequence[Mapping[str, Any]]]],
) -> list[str]:
    usage_by_role: dict[tuple[str, str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for experiment, rows in groups:
        for row in rows:
            for usage in row.get("api_usage", ()):
                usage_by_role[
                    (
                        experiment,
                        str(usage.get("role", "unknown")),
                        str(usage.get("evidence_target") or "未登记"),
                    )
                ].append(usage)
    lines = [
        "| 正式实验 | 模型角色 | 论文证据职责 | 请求数 | Prompt token | Completion token | 重试 | 延迟秒 | 供应商费用（元） |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for (experiment, role, evidence_target), values in sorted(usage_by_role.items()):
        prompts = [value.get("prompt_tokens") for value in values]
        completions = [value.get("completion_tokens") for value in values]
        costs = [value.get("cost_cny") for value in values]
        lines.append(
            f"| {experiment} | {role} | {evidence_target} | "
            f"{sum(int(value.get('request_count', 0)) for value in values)} | "
            f"{'—' if any(value is None for value in prompts) else sum(prompts)} | "
            f"{'—' if any(value is None for value in completions) else sum(completions)} | "
            f"{sum(int(value.get('retries', 0)) for value in values)} | "
            f"{sum(float(value.get('latency_seconds', 0)) for value in values):.2f} | "
            f"{'未提供' if any(value is None for value in costs) else f'{sum(float(value) for value in costs):.4f}'} |"
        )
    return lines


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
    if (
        len(selection) != 440
        or len({row["task_id"] for row in selection}) != 440
        or len(attribution) != 120
        or len({row["task_id"] for row in attribution}) != 120
    ):
        raise RuntimeError("cross-dataset conclusions require complete LongMemEval 440/120 results")
    if len({row["conversation_id"] for row in locomo}) != 8:
        raise RuntimeError("cross-dataset conclusions require all eight LoCoMo test conversations")
    commits = {
        str(row["git_commit"])
        for rows in (selection, attribution, locomo)
        for row in rows
    }
    if len(commits) != 1:
        raise ValueError("cross-dataset conclusions cannot mix code commits")
    configs = []
    for name, rows in (
        ("LongMemEval selection", selection),
        ("LongMemEval attribution", attribution),
        ("LoCoMo rules", locomo),
    ):
        hashes = {str(row["config_hash"]) for row in rows}
        if len(hashes) != 1:
            raise ValueError(f"{name} rows mix configurations")
        configs.append((name, next(iter(hashes)), rows[0]["config"]))
    support = [
        _verdict(item) == "supported"
        for row in attribution
        for item in row.get("validation_evidence", ())
        if _verdict(item) != "inconclusive"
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
    selection_vs_retrieval = _accuracy(selection, "contextual_set") - _accuracy(
        selection, "hybrid_top4"
    )
    selection_vs_blind = _accuracy(selection, "contextual_set") - _accuracy(
        selection, "relation_blind_batch"
    )
    verification_delta = _accuracy(selection, "contextual_verified") - _accuracy(
        selection, "contextual_set"
    )
    relation_control_delta = _accuracy(
        selection, "contextual_verified"
    ) - _accuracy(selection, "equal_call_relation_blind")
    attribution_support = None if not support else sum(support) / len(support)
    conditional_delta = mean(conditional_deltas)
    selective_delta = mean(selective_deltas)
    recall_cases = [
        str(row["task_id"])
        for row in selection
        if row["candidate_diagnostic"].get("candidate_hit_at_12") is False
    ]
    selection_cases = [
        str(row["task_id"])
        for row in selection
        if row["candidate_diagnostic"].get("candidate_hit_at_12") is True
        and not row["methods"]["contextual_set"]["judge"]["correct"]
    ]
    unsupported_attribution = [
        str(row["task_id"])
        for row in attribution
        if any(
            _verdict(item) == "contradicted"
            for item in row.get("validation_evidence", ())
        )
    ]
    negative_transfer = [
        str(row["chain_id"])
        for row in locomo
        if (
            float(row["conditions"]["conditional_rules"]["mismatched"]["judge"]["correct"])
            - float(row["conditions"]["no_writeback"]["mismatched"]["judge"]["correct"])
            > 0
            or float(row["conditions"]["conditional_rules"]["unrelated"]["judge"]["correct"])
            - float(row["conditions"]["no_writeback"]["unrelated"]["judge"]["correct"])
            > 0
        )
    ]
    lines = [
        "# 跨数据集消融与结论",
        "",
        "## 研究问题与唯一变量",
        "",
        "本报告回答集合级任务—环境决策、显式关系、充分性验证、结果归因和条件化规则迁移是否在各自预注册对照中产生差异。每个比较只使用相应正式实验中固定的唯一变量，不把三个数据集任务直接合并成一个分数。",
        "",
        f"Git commit：`{next(iter(commits))}`",
        "",
        "## 数据、配置与 Prompt 版本",
        "",
        "| 正式实验 | Manifest | Manifest 哈希 | 配置哈希 | 模型与温度 | Prompt 版本 |",
        "|---|---|---|---|---|---|",
        *[
            f"| {name} | `{config.get('manifest', config.get('audit_manifest'))}` | "
            f"`{config.get('manifest_hash', config.get('audit_manifest_hash'))}` | "
            f"`{config_hash}` | `{config['config']['model_id']}` / "
            f"`{config['config']['temperature']}` | `{config['prompt_versions']}` |"
            for name, config_hash, config in configs
        ],
        "",
        "## 预注册比较结果",
        "",
        "| 研究比较 | 结果差值 |",
        "|---|---:|",
        f"| 任务—环境条件化集合选择 − 混合检索前四项经验 | {selection_vs_retrieval:.4f} |",
        f"| 任务—环境条件化集合选择 − 关系盲批量评分后选择 | {selection_vs_blind:.4f} |",
        f"| 增加关系感知集合验证 − 任务—环境条件化集合选择 | {verification_delta:.4f} |",
        f"| 增加关系感知集合验证 − 相同调用次数但不分析关系 | {relation_control_delta:.4f} |",
        f"| 成员—关系归因受控重放支持率 | {'—' if attribution_support is None else f'{attribution_support:.4f}'} |",
        f"| LoCoMo 条件化迁移差 | {conditional_delta:.4f} |",
        f"| LoCoMo 选择性迁移差 | {selective_delta:.4f} |",
        "",
        "## API 调用对应的论文证据",
        "",
        *_cost_table(
            (
                ("LongMemEval 集合选择", selection),
                ("LongMemEval 成员关系归因", attribution),
                ("LoCoMo 条件化规则迁移", locomo),
            )
        ),
        "",
        "上述调用分别进入集合选择主结果与等调用控制、归因消融与受控重放、条件化迁移与成本分析；内容缓存命中不重复计为模型请求。",
        "",
        "## 典型案例与失败类型",
        "",
        f"- LongMemEval 候选召回失败（前 5 个）：{', '.join(recall_cases[:5]) or '无'}",
        f"- 候选已命中但集合方法回答失败（前 5 个）：{', '.join(selection_cases[:5]) or '无'}",
        f"- 归因未获重放支持（前 5 个）：{', '.join(unsupported_attribution[:5]) or '无'}",
        f"- LoCoMo 条件不匹配或无关对象被强化（前 5 条）：{', '.join(negative_transfer[:5]) or '无'}",
        "",
        "## 当前结果能够支持的结论",
        "",
        f"- 集合级任务—环境决策相对普通检索的观察差值为 {selection_vs_retrieval:.4f}，相对关系盲评分为 {selection_vs_blind:.4f}。",
        f"- 关系感知验证相对未验证集合的观察差值为 {verification_delta:.4f}，相对等调用关系盲控制为 {relation_control_delta:.4f}。",
        f"- 条件化规则的条件匹配减条件不匹配迁移差为 {conditional_delta:.4f}，相关减无关迁移差为 {selective_delta:.4f}。",
        "- 这些结论仅对应预注册条件下的观察差异；统计不确定性、任务类型异质性和失败案例必须结合三份数据集报告解释。",
        "",
        "本报告仅在三组正式实验全部完成后生成，不混入旧逐候选结果、失败行或不同 commit 的输出。",
    ]
    _atomic_markdown(report_path, "\n".join(lines))
    return report_path


__all__ = ["write_cross_dataset_report"]
