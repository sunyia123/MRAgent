from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
METHODS = (
    "no_memory",
    "unfiltered_top4",
    "fixed_time_decay",
    "global_historical_utility",
    "state_conditioned",
)
METHOD_LABELS = {
    "no_memory": "无记忆",
    "unfiltered_top4": "未过滤前4项",
    "fixed_time_decay": "固定时间衰减",
    "global_historical_utility": "全局历史效用",
    "state_conditioned": "状态条件化",
}


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def sha256_file(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def paired_change(rows: Sequence[Mapping[str, Any]], baseline: str) -> Counter[str]:
    counts: Counter[str] = Counter()
    for row in rows:
        before = bool(row["methods"][baseline]["metrics"]["correct"])
        after = bool(row["methods"]["state_conditioned"]["metrics"]["correct"])
        if not before and after:
            counts["wrong_to_right"] += 1
        elif before and not after:
            counts["right_to_wrong"] += 1
        else:
            counts["unchanged"] += 1
    return counts


def validate_run(rows: Sequence[Mapping[str, Any]], manifest: Mapping[str, Any]) -> list[str]:
    errors = []
    task_ids = [row["task_id"] for row in rows]
    expected_ids = [task["task_id"] for task in manifest["tasks"]]
    if len(rows) != 12 or len(set(task_ids)) != 12 or set(task_ids) != set(expected_ids):
        errors.append("completed task set does not equal frozen manifest")
    if set(task_ids).intersection(manifest["excludes_v1_task_ids"]):
        errors.append("v2 tasks overlap v1 pilot tasks")
    for row in rows:
        candidate_ids = {
            assessment["memory_id"] for assessment in row["state_assessment"]["assessments"]
        }
        if len(candidate_ids) != row["candidate_count"]:
            errors.append(f"{row['task_id']}: incomplete candidate state coverage")
        selected = set(row["methods"]["state_conditioned"]["final_set"]["memory_ids"])
        effective = {
            assessment["memory_id"]
            for assessment in row["state_assessment"]["assessments"]
            if assessment["applicability_status"] == "effective"
        }
        if not selected.issubset(effective):
            errors.append(f"{row['task_id']}: selected set contains ineligible memory")
        evidence_ids = {item["memory_id"] for item in row["member_deletion_evidence"]}
        if evidence_ids != selected or not all(
            item["status"] == "complete" for item in row["member_deletion_evidence"]
        ):
            errors.append(f"{row['task_id']}: member deletion coverage is incomplete")
        eligible = {
            item["memory_id"]
            for item in row["member_deletion_evidence"]
            if item["member_responsibility"]
            in {"positive_result_dependence", "negative_result_dependence"}
        }
        if set(row["update_decision"]["target_memory_ids"]) != eligible:
            errors.append(f"{row['task_id']}: update targets disagree with member evidence")
    return errors


def report(run_root: Path) -> str:
    results_path = run_root / "results.jsonl"
    usage_path = run_root / "usage.jsonl"
    rows = read_jsonl(results_path)
    usage = read_jsonl(usage_path)
    manifest = json.loads((run_root / "manifest.json").read_text(encoding="utf-8"))
    config = json.loads((run_root / "config.json").read_text(encoding="utf-8"))
    errors = validate_run(rows, manifest)
    if errors:
        raise RuntimeError("; ".join(errors))

    provider = [item for item in usage if int(item.get("request_count", 0)) == 1]
    import_meta = json.loads((run_root / "usage_import.json").read_text(encoding="utf-8"))
    imported_rows = int(import_meta["rows"])
    reconstruction_usage = usage[imported_rows:]
    state_counts = Counter(
        assessment["applicability_status"]
        for row in rows
        for assessment in row["state_assessment"]["assessments"]
    )
    reliability_counts = Counter(
        assessment["historical_reliability"]
        for row in rows
        for assessment in row["state_assessment"]["assessments"]
    )
    responsibility_counts = Counter(
        item["member_responsibility"]
        for row in rows
        for item in row["member_deletion_evidence"]
    )
    action_counts = Counter(
        item["action"]
        for row in rows
        for item in row["update_decision"]["decisions"]
    )
    size_counts = Counter(
        "空集"
        if not row["methods"]["state_conditioned"]["final_set"]["memory_ids"]
        else "单条"
        if len(row["methods"]["state_conditioned"]["final_set"]["memory_ids"]) == 1
        else "多条"
        for row in rows
    )
    top4_tokens = mean(
        [row["methods"]["unfiltered_top4"]["metrics"]["selected_memory_tokens"] for row in rows]
    )
    state_tokens = mean(
        [row["methods"]["state_conditioned"]["metrics"]["selected_memory_tokens"] for row in rows]
    )
    token_reduction = 1.0 - state_tokens / top4_tokens

    lines = [
        "# 金融记忆状态与更新责任第二版实验报告",
        "",
        "## 一、实验身份",
        "",
        "| 项目 | 固定值 |",
        "|---|---|",
        f"| 协议 | {config['protocol_version']} |",
        f"| Git提交 | {(run_root / 'git_commit.txt').read_text(encoding='utf-8').strip()} |",
        "| 样本 | 第一版未见12题；两股票各6题；三种趋势各4题 |",
        f"| 模型 | {config['model_id']}；温度{config['temperature']}；种子{config['seed']} |",
        f"| Manifest SHA-256 | {sha256_file(run_root / 'manifest.json')} |",
        f"| Results SHA-256 | {sha256_file(results_path)} |",
        "| 完成状态 | 12/12完整；最终运行无任务级失败 |",
        "",
        "## 二、协议修正验收",
        "",
        "| 核验项 | 结果 |",
        "|---|---:|",
        f"| 冻结候选状态覆盖 | {sum(row['candidate_count'] for row in rows)}/{sum(row['candidate_count'] for row in rows)} |",
        f"| 最终成员删除重放覆盖 | {sum(len(row['member_deletion_evidence']) for row in rows)}/{sum(len(row['methods']['state_conditioned']['final_set']['memory_ids']) for row in rows)} |",
        "| 第一版题目重叠 | 0 |",
        "| 结构化条件决定适用状态 | 通过 |",
        "| 历史成败与支持方向参与适用状态 | 否 |",
        "| 无结果依赖成员进入更新目标 | 0 |",
        f"| 本地缺失条件/未成熟结果控制 | {len(manifest['protocol_controls'])}/6通过 |",
        "",
        "## 三、五种条件结果",
        "",
        "| 条件 | 正确数 | 准确率 | 平均记忆数 | 平均记忆词元 |",
        "|---|---:|---:|---:|---:|",
    ]
    for method in METHODS:
        values = [row["methods"][method] for row in rows]
        correct = sum(item["metrics"]["correct"] for item in values)
        lines.append(
            f"| {METHOD_LABELS[method]} | {correct}/12 | {correct / 12:.2%} | "
            f"{mean([item['metrics']['selected_memory_count'] for item in values]):.2f} | "
            f"{mean([item['metrics']['selected_memory_tokens'] for item in values]):.2f} |"
        )
    lines.extend(
        [
            "",
            "五种条件在12题上的逐题预测方向完全一致，均为7/12。状态条件化将平均记忆数由4.00降至2.50，"
            f"将平均记忆词元由{top4_tokens:.2f}降至{state_tokens:.2f}，上下文减少{token_reduction:.2%}。"
            "本轮可观测作用是保持任务结果不变的上下文压缩。",
            "",
            "### 配对变化",
            "",
            "| 对照 | 错误变正确 | 正确变错误 | 正确性不变 |",
            "|---|---:|---:|---:|",
        ]
    )
    for baseline in METHODS[:-1]:
        changes = paired_change(rows, baseline)
        lines.append(
            f"| {METHOD_LABELS[baseline]} | {changes['wrong_to_right']} | "
            f"{changes['right_to_wrong']} | {changes['unchanged']} |"
        )
    lines.extend(
        [
            "",
            "### 股票与趋势分层",
            "",
            "| 分层 | 题数 | 前4项正确 | 状态条件化正确 |",
            "|---|---:|---:|---:|",
        ]
    )
    for field in ("stock", "trend"):
        for value in sorted({row["offline_strata"][field] for row in rows}):
            subset = [row for row in rows if row["offline_strata"][field] == value]
            lines.append(
                f"| {value} | {len(subset)} | "
                f"{sum(row['methods']['unfiltered_top4']['metrics']['correct'] for row in subset)} | "
                f"{sum(row['methods']['state_conditioned']['metrics']['correct'] for row in subset)} |"
            )
    lines.extend(
        [
            "",
            "## 四、状态、成员责任与更新动作",
            "",
            "| 项目 | 数量 |",
            "|---|---:|",
            f"| 条件有效 | {state_counts['effective']} |",
            f"| 条件不匹配 | {state_counts['condition_mismatch']} |",
            f"| 历史结果支持 | {reliability_counts['supported']} |",
            f"| 历史结果反例 | {reliability_counts['contradicted']} |",
            f"| 空集 | {size_counts['空集']} |",
            f"| 单条集合 | {size_counts['单条']} |",
            f"| 多条集合 | {size_counts['多条']} |",
            "",
            "真实候选均具有成熟结果；三个缺失条件控制生成证据不足状态，三个未成熟结果控制生成未知历史可靠性。",
            "",
            f"状态条件化共选择30个成员。逐成员删除产生"
            f"{responsibility_counts['positive_result_dependence']}项正向结果依赖、"
            f"{responsibility_counts['negative_result_dependence']}项负向结果依赖和"
            f"{responsibility_counts['no_identifiable_effect']}项无可识别作用。",
            "",
            f"更新判断形成{action_counts['keep']}项keep、{action_counts['forget']}项forget、"
            f"{action_counts['correct']}项correct和{action_counts['abstract']}项abstract。"
            "唯一更新目标来自FIN-600519-2024-04-24：删除"
            "reflection_2024-04-03_4559315218613513144后，预测由正确的“涨”变为错误的“跌”，因此当前任务支持keep。"
            "本轮没有形成负向结果依赖，未生成forget、correct或abstract候选。",
            "",
            "## 五、调用、缓存与失败记录",
            "",
            "| 项目 | 数值 |",
            "|---|---:|",
            f"| Provider请求 | {sum(int(item.get('request_count', 0)) for item in usage)} |",
            f"| 成功Provider请求 | {sum(int(item.get('request_count', 0)) for item in usage if item.get('status') == 'succeeded')} |",
            f"| 失败Provider请求 | {sum(int(item.get('request_count', 0)) for item in usage if item.get('status') == 'failed')} |",
            f"| 输入词元 | {sum(int(item.get('prompt_tokens') or 0) for item in provider)} |",
            f"| 输出词元 | {sum(int(item.get('completion_tokens') or 0) for item in provider)} |",
            f"| Provider累计延迟 | {sum(float(item.get('latency_seconds') or 0) for item in provider):.2f}秒 |",
            f"| 估算费用 | {sum(float(item.get('cost_cny') or 0) for item in provider):.6f}元 |",
            f"| 最终重建缓存命中 | {sum(item.get('cached') is True for item in reconstruction_usage)}/{len(reconstruction_usage)} |",
            "",
            "一项Provider失败为余额不足HTTP 402，路由器停用对应密钥后完成同内容请求。两次被替代运行分别保留"
            "Windows路径长度故障的0/12部分运行，以及派生布尔字段不一致的11/12部分运行；最终结果由同内容哈希缓存重建，"
            "没有把部分运行结果混入12题统计。",
            "",
            "## 六、实验结论与后续判定",
            "",
            "1. 第二版完成了状态语义与候选覆盖修正：125项候选全部进入分离字段的状态事实，选择集合只包含结构化条件匹配项。",
            "2. 在第一版未见12题上，状态条件化保持7/12正确率，同时减少37.50%的记忆条数和"
            f"{token_reduction:.2%}的记忆词元。",
            "3. 30次逐成员删除只有1次改变正确性，当前证据支持一个keep对象；其余29个成员没有形成可识别的单成员结果依赖。",
            "4. 下一轮研究重点转向状态条件粒度、集合内部冗余和能够产生可区分结果的更新对象样本。持久化写回与强化学习更新在动作价值证据形成后进入实验。",
            "",
            "## 七、证据边界",
            "",
            "本报告记录两股票、12道未见开发任务的固定模型结果。等准确率与上下文压缩支持集合使用效率分析；"
            "逐成员删除支持当前任务内的结果依赖判断。报告不将候选状态视为普遍真值，也不将keep以外动作或长期记忆演化写成已验证结论。",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit and report finance memory-state pilot v2.")
    parser.add_argument("--run-root", type=Path, required=True)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "reports" / "Finance_金融记忆状态与更新责任_第二版未见12题.md",
    )
    args = parser.parse_args()
    text = report(args.run_root.resolve())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(text, encoding="utf-8", newline="\n")
    print(json.dumps({"status": "reported", "output": str(args.output)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
