from __future__ import annotations

import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.longmemeval_formal_common import (
    FORMAL_CONDITIONS,
    git_commit,
    jsonl_rows,
)


def _mean(rows: list[dict], field: str) -> str:
    values = [float(row[field]) for row in rows if row.get(field) is not None]
    return "未提供" if not values else f"{statistics.fmean(values):.4f}"


def _usage(paths: list[Path]) -> dict[tuple[str, str], dict[str, float | int | None]]:
    grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for path in paths:
        for row in jsonl_rows(path):
            task_id = str(row.get("task_id", "shared"))
            condition = task_id.split(":", 1)[0]
            if condition not in FORMAL_CONDITIONS.values():
                condition = "shared"
            grouped[(condition, str(row["role"]))].append(row)
    result = {}
    for key, rows in grouped.items():
        prompt = [row.get("prompt_tokens") for row in rows]
        completion = [row.get("completion_tokens") for row in rows]
        result[key] = {
            "requests": sum(int(row.get("request_count", 1)) for row in rows),
            "prompt_tokens": None if any(value is None for value in prompt) else sum(prompt),
            "completion_tokens": None if any(value is None for value in completion) else sum(completion),
            "retries": sum(int(row.get("retries", 0)) for row in rows),
            "latency_seconds": sum(float(row.get("latency_seconds", 0)) for row in rows),
        }
    return result


def _token(value: int | None) -> str:
    return "未完整提供" if value is None else str(value)


def run() -> Path:
    commit = git_commit(require_clean=True)
    commit_root = ROOT / "runs" / "formal" / "longmemeval" / commit
    complete = json.loads((commit_root / "complete.json").read_text(encoding="utf-8"))
    if complete.get("status") != "complete" or complete.get("git_commit") != commit:
        raise ValueError("formal LongMemEval experiment is incomplete")

    split_rows: dict[str, tuple[list[dict], list[dict]]] = {}
    usage_paths = []
    for split_name in ("dev60", "test440"):
        root = commit_root / split_name
        rows = list(jsonl_rows(root / "controls" / "raw.jsonl"))
        split_rows[split_name] = (
            [row for row in rows if row.get("phase") == "online"],
            [row for row in rows if row.get("phase") == "offline_evaluation"],
        )
        usage_paths.extend(
            [
                root / "shared_preprocess" / "usage.jsonl",
                root / "shared_candidates" / "usage.jsonl",
                root / "controls" / "usage.jsonl",
            ]
        )
    usage = _usage(usage_paths)

    lines = [
        "# LongMemEval 经验选择实验报告",
        "",
        f"- 结果提交：`{commit}`",
        "- 正式条件：L0—L6",
        "- 模型：`deepseek-ai/DeepSeek-V4-Flash`，temperature=0.1",
        "- 开发集：冻结 60 题；主测试：冻结且未见 440 题",
        "",
    ]
    for split_name, title in (("dev60", "冻结开发集 60 题"), ("test440", "未见主测试 440 题")):
        online, offline = split_rows[split_name]
        lines.extend(
            [
                f"## {title}",
                "",
                "| 条件 | Answer F1 | Judge 正确率 | Session evidence recall | Turn evidence recall | 平均选中经验数 | Reader 平均引用数 | Pair 触发率 |",
                "|---|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for condition in FORMAL_CONDITIONS.values():
            condition_online = [row for row in online if row["condition_id"] == condition]
            condition_offline = [row for row in offline if row["condition_id"] == condition]
            pair_triggered = [
                bool(row.get("selection_trace", {}).get("pair_run", {}).get("triggered"))
                for row in condition_online
                if condition == "L5"
            ]
            pair_rate = (
                "—"
                if not pair_triggered
                else f"{sum(pair_triggered) / len(pair_triggered):.4f}"
            )
            lines.append(
                "| {condition} | {f1} | {judge} | {session} | {turn} | {selected:.4f} | {cited:.4f} | {pair} |".format(
                    condition=condition,
                    f1=_mean(condition_offline, "answer_f1"),
                    judge=_mean(
                        [
                            {"value": 1 if row.get("judge_correct") else 0}
                            for row in condition_offline
                            if row.get("judge_correct") is not None
                        ],
                        "value",
                    ),
                    session=_mean(condition_offline, "session_evidence_recall"),
                    turn=_mean(condition_offline, "turn_evidence_recall"),
                    selected=statistics.fmean(
                        len(row["selected_memory_ids"]) for row in condition_online
                    ),
                    cited=statistics.fmean(
                        len(row["reader_result"]["cited_memory_ids"])
                        for row in condition_online
                    ),
                    pair=pair_rate,
                )
            )
        lines.append("")

    lines.extend(
        [
            "## 模型调用与成本记录",
            "",
            "| 条件 | 角色 | 请求数 | 输入 token | 输出 token | 重试 | 延迟秒 |",
            "|---|---|---:|---:|---:|---:|---:|",
        ]
    )
    for (condition, role), value in sorted(usage.items()):
        lines.append(
            f"| {condition} | {role} | {value['requests']} | {_token(value['prompt_tokens'])} | {_token(value['completion_tokens'])} | {value['retries']} | {value['latency_seconds']:.3f} |"
        )
    lines.extend(
        [
            "",
            "## 结果边界",
            "",
            "本报告只汇总同一 Git commit 下的正式条件记录。在线阶段使用独立 online 输入；标准答案、官方 evidence、question_type 与 Judge 结果仅在全部 Reader 结果完成后进入离线评价。",
            "",
        ]
    )
    path = commit_root / "reports" / "LongMemEval_experience_selection_report.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    return path


if __name__ == "__main__":
    print(run())
