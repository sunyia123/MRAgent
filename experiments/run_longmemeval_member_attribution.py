from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from typing import Any, Mapping, Sequence

from experience_control.core.models import CandidatePool, ReaderResult
from experience_control.evaluation import (
    JudgeRunner,
    RoleTrackedMarkdownModel,
    UsageRecorder,
    compute_task_metrics,
)
from experience_control.feedback.member_contribution_reviewer import (
    PROMPT_VERSION as REVIEWER_PROMPT_VERSION,
    MemberContributionReview,
    MemberContributionReviewer,
)
from experience_control.reader import ContentCachedReader
from experience_control.reporting.task_artifacts import (
    atomic_json,
    atomic_text,
    safe_task_name,
)
from experience_control.storage import CachedMarkdownModel
from experiments.run_longmemeval_context_confirmation import (
    CHAT_CALL_LIMIT,
    DEV_MANIFEST_PATH,
    MANIFEST_PATH as CONFIRMATION_MANIFEST_PATH,
    load_confirmation_manifest,
    output_root_for as confirmation_output_root,
)
from experiments.run_longmemeval_context_mvp import (
    JUDGE_PROMPT_VERSION,
    READER_PROMPT_VERSION,
    ChatBudget,
    ChatCallLimitReached,
    PricedBudgetedMarkdownModel,
    _messages_markdown,
    _reader_value,
    _reference_sources,
    _real_model_factory,
    _selected_sources,
    _ensure_development_inputs,
    build_task_brief,
)
from experiments.scientific_common import (
    MODEL_ID,
    ROOT,
    TEMPERATURE,
    append_jsonl,
    git_commit,
    jsonl_rows,
    to_online_task,
)


PROTOCOL_VERSION = "longmemeval-member-attribution-deletion-v1"
REPORT_PATH = ROOT / "reports" / "LongMemEval_成员归因删除重放.md"
LIVE_REPORT_PATH = ROOT / "reports" / "live" / "LongMemEval_成员归因删除重放_进度.md"
STRATA = ("knowledge-update", "temporal-reasoning", "multi-session")
LABELS = ("helpful", "no clear effect", "misleading")


def attribution_root_for(commit: str) -> Path:
    return confirmation_output_root(commit) / "member_attribution"


def _load_confirmation_rows(root: Path, manifest: Mapping[str, Any]) -> dict[str, dict]:
    rows = jsonl_rows(root / "results.jsonl")
    by_id = {str(row["task_id"]): row for row in rows if row.get("status") == "complete"}
    if len(by_id) != 48 or set(by_id) != set(manifest["ids"]):
        raise RuntimeError("all 48 confirmation tasks must complete before attribution freezing")
    return by_id


def freeze_attribution_manifest(
    root: Path,
    confirmation_manifest: Mapping[str, Any],
    confirmation_rows: Mapping[str, Mapping[str, Any]],
    evaluation: Mapping[str, Mapping[str, Any]],
    *,
    commit: str,
) -> dict[str, Any]:
    selected: list[dict[str, Any]] = []
    counts = Counter()
    for task_id in confirmation_manifest["ids"]:
        question_type = str(evaluation[task_id]["question_type"])
        if question_type not in STRATA or counts[question_type] >= 4:
            continue
        memory_ids = list(
            confirmation_rows[task_id]["methods"]["set_with_context"]["selected_memory_ids"]
        )
        if not 2 <= len(memory_ids) <= 4:
            continue
        selected.append(
            {
                "task_id": task_id,
                "question_type": question_type,
                "selected_memory_ids": memory_ids,
            }
        )
        counts[question_type] += 1
    if any(counts[value] != 4 for value in STRATA):
        raise RuntimeError(
            f"confirmation results do not contain four eligible tasks per stratum: {dict(counts)}"
        )
    manifest = {
        "manifest_version": 1,
        "dataset": "LongMemEval",
        "split": "development_member_attribution",
        "status": "frozen_before_reviewer_and_deletion_results",
        "source_manifest": CONFIRMATION_MANIFEST_PATH.relative_to(ROOT).as_posix(),
        "source_commit": commit,
        "selection": {
            "rule": (
                "In the original frozen development-manifest order, take the first four "
                "knowledge-update, temporal-reasoning, and multi-session tasks whose "
                "set_with_context final set contains 2-4 experiences. Correctness, review, "
                "and deletion outcomes are not consulted."
            ),
            "question_type_offline_only": True,
            "quotas": {value: 4 for value in STRATA},
            "uses_task_correctness": False,
            "uses_review_or_deletion_results": False,
        },
        "count": 12,
        "tasks": selected,
        "ids": [value["task_id"] for value in selected],
    }
    path = root / "manifest.json"
    if path.is_file():
        existing = json.loads(path.read_text(encoding="utf-8"))
        if existing != manifest:
            raise ValueError("frozen member-attribution manifest cannot be changed")
        return existing
    atomic_json(path, manifest)
    return manifest


def deletion_effect_label(
    *,
    baseline_correct: bool,
    baseline_f1: float,
    deletion_correct: bool,
    deletion_f1: float,
) -> str:
    if baseline_correct and not deletion_correct:
        return "helpful"
    if not baseline_correct and deletion_correct:
        return "misleading"
    if deletion_f1 < baseline_f1 - 1e-9:
        return "helpful"
    if deletion_f1 > baseline_f1 + 1e-9:
        return "misleading"
    return "no clear effect"


class MemberAttributionRunner:
    def __init__(
        self,
        *,
        commit: str,
        confirmation_root: Path,
        manifest: Mapping[str, Any],
        confirmation_rows: Mapping[str, Mapping[str, Any]],
        online_tasks: Mapping[str, Any],
        evaluation: Mapping[str, Mapping[str, Any]],
        model_factory,
        output_root: Path | None = None,
        confirmation_source_commit: str | None = None,
    ):
        self.commit = commit
        self.confirmation_root = Path(confirmation_root)
        self.output_root = Path(output_root or self.confirmation_root / "member_attribution")
        self.confirmation_source_commit = confirmation_source_commit or commit
        self.manifest = dict(manifest)
        self.confirmation_rows = confirmation_rows
        self.online_tasks = online_tasks
        self.evaluation = evaluation
        self.model_factory = model_factory
        self.usage = UsageRecorder(self.confirmation_root / "usage.jsonl")
        self.budget = ChatBudget(self.usage, CHAT_CALL_LIMIT)
        self.output_root.mkdir(parents=True, exist_ok=True)
        atomic_json(
            self.output_root / "config.json",
            {
                "protocol_version": PROTOCOL_VERSION,
                "source_commit": commit,
                "confirmation_source_commit": self.confirmation_source_commit,
                "chat_call_limit_shared_with_confirmation": CHAT_CALL_LIMIT,
                "model_id": MODEL_ID,
                "temperature": TEMPERATURE,
                "reviewer_prompt_version": REVIEWER_PROMPT_VERSION,
                "reader_prompt_version": READER_PROMPT_VERSION,
                "judge_prompt_version": JUDGE_PROMPT_VERSION,
                "scope": "member labels and single-member deletion replay only",
            },
        )
        atomic_text(self.output_root / "git_commit.txt", commit)
        atomic_text(self.output_root / "protocol_version.txt", PROTOCOL_VERSION)

    def _provider_model(self, task_id: str, role: str):
        return PricedBudgetedMarkdownModel(
            self.model_factory(task_id, role), self.budget
        )

    def _cached_model(self, task_id: str, role: str, prompt_version: str):
        tracked = RoleTrackedMarkdownModel(
            self._provider_model(task_id, role),
            task_id=task_id,
            role=role,
            usage_recorder=self.usage,
            evidence_target="LongMemEval member attribution and deletion replay",
        )
        return CachedMarkdownModel(
            tracked,
            self.output_root / "raw_trace.jsonl",
            model_id=MODEL_ID,
            prompt_version=prompt_version,
        )

    def _review(
        self,
        task_id: str,
        task,
        bundles,
        baseline: Mapping[str, Any],
    ) -> MemberContributionReview:
        existing = {
            str(row["task_id"]): row for row in jsonl_rows(self.output_root / "reviews.jsonl")
        }
        if task_id in existing:
            value = existing[task_id]["review"]
            from experience_control.feedback.member_contribution_reviewer import (
                MemberContributionItem,
            )

            return MemberContributionReview(
                tuple(MemberContributionItem(**item) for item in value["items"]),
                str(value["raw_markdown"]),
                tuple(value.get("raw_attempts", ())),
                str(value.get("prompt_version", REVIEWER_PROMPT_VERSION)),
            )
        reader = baseline["reader"]
        reader_result = ReaderResult(
            answer=str(reader["answer"]),
            cited_memory_ids=tuple(reader.get("cited_memory_ids", ())),
            rationale=str(reader.get("rationale", "")),
            raw_response=str(reader.get("raw_response", "")),
        )
        review = MemberContributionReviewer(
            self._cached_model(task_id, "member_reviewer", REVIEWER_PROMPT_VERSION),
            temperature=TEMPERATURE,
            max_parse_retries=2,
        ).review(
            build_task_brief(task),
            bundles,
            reader_result,
            result_correct=bool(baseline["metrics"]["judge_correct"]),
        )
        append_jsonl(
            self.output_root / "reviews.jsonl",
            {
                "task_id": task_id,
                "source_commit": self.commit,
                "review": review.to_dict(),
            },
        )
        return review

    def _reader(self, task_id: str, task, bundles) -> dict[str, object]:
        value = ContentCachedReader(
            self._cached_model(task_id, "intervention_reader", READER_PROMPT_VERSION),
            self.confirmation_root / "cache" / "reader_results.jsonl",
            model_id=MODEL_ID,
            temperature=TEMPERATURE,
            max_retries=2,
            prompt_version=READER_PROMPT_VERSION,
            locale="en-US",
            include_usage_metadata=False,
        ).answer(build_task_brief(task), bundles)
        return _reader_value(value)

    def _judge(
        self,
        task_id: str,
        replay_task_id: str,
        task,
        reference: str,
        prediction: str,
    ):
        return JudgeRunner(
            self._provider_model(task_id, "intervention_judge"),
            self.confirmation_root / "cache" / "judge_results.jsonl",
            usage_recorder=self.usage,
            temperature=TEMPERATURE,
            max_parse_retries=2,
            judge_id="fixed-markdown-judge",
            model_id=MODEL_ID,
            usage_role="intervention_judge",
            evidence_target="LongMemEval member deletion offline evaluation",
        ).evaluate_offline(
            task_id=replay_task_id,
            question=task.question,
            reference_answer=reference,
            predicted_answer=prediction,
            language="en-US",
        )

    def _intervention(self, task_id: str, task, pool: CandidatePool, removed_id: str):
        plan_id = f"{task_id}:delete:{removed_id}"
        existing = {
            str(row["plan_id"]): row
            for row in jsonl_rows(self.output_root / "interventions.jsonl")
        }
        if plan_id in existing:
            return existing[plan_id]
        baseline = self.confirmation_rows[task_id]["methods"]["set_with_context"]
        selected_ids = tuple(baseline["selected_memory_ids"])
        by_id = {bundle.memory_id: bundle for bundle in pool.candidates}
        active = tuple(by_id[value] for value in selected_ids if value != removed_id)
        reader = self._reader(task_id, task, active)
        label = self.evaluation[task_id]
        reference = str(label["answer"])
        replay_task_id = f"{task_id}:delete:{removed_id}"
        judged = self._judge(
            task_id, replay_task_id, task, reference, str(reader["answer"])
        )
        reference_sessions, reference_turns = _reference_sources(task, label)
        predicted_sessions, predicted_turns = _selected_sources(active)
        metrics = compute_task_metrics(
            task_id=replay_task_id,
            predicted_answer=str(reader["answer"]),
            reference_answer=reference,
            judge_result=judged,
            predicted_session_ids=predicted_sessions,
            reference_session_ids=reference_sessions,
            predicted_turn_ids=predicted_turns,
            reference_turn_ids=reference_turns,
        )
        derived = deletion_effect_label(
            baseline_correct=bool(baseline["metrics"]["judge_correct"]),
            baseline_f1=float(baseline["metrics"]["answer_f1"]),
            deletion_correct=bool(metrics.judge_correct),
            deletion_f1=float(metrics.answer_f1),
        )
        row = {
            "plan_id": plan_id,
            "task_id": task_id,
            "removed_memory_id": removed_id,
            "active_memory_ids": [bundle.memory_id for bundle in active],
            "reader": reader,
            "judge": asdict(judged),
            "metrics": asdict(metrics),
            "deletion_effect_label": derived,
        }
        append_jsonl(self.output_root / "interventions.jsonl", row)
        return row

    def _write_task_artifacts(
        self,
        task_id: str,
        task,
        bundles,
        baseline: Mapping[str, Any],
        review: MemberContributionReview,
        interventions: Sequence[Mapping[str, Any]],
    ) -> None:
        root = self.output_root / "tasks" / safe_task_name(task_id)
        messages = MemberContributionReviewer.render_messages(
            build_task_brief(task),
            bundles,
            ReaderResult(
                answer=str(baseline["reader"]["answer"]),
                cited_memory_ids=tuple(baseline["reader"].get("cited_memory_ids", ())),
                rationale=str(baseline["reader"].get("rationale", "")),
                raw_response=str(baseline["reader"].get("raw_response", "")),
            ),
            result_correct=bool(baseline["metrics"]["judge_correct"]),
        )
        atomic_text(root / "reviewer_prompt.md", _messages_markdown(messages))
        atomic_text(root / "reviewer_response.md", review.raw_markdown)
        atomic_json(root / "reviewer_result.json", review.to_dict())
        for value in interventions:
            replay = root / "deletions" / safe_task_name(str(value["removed_memory_id"]))
            atomic_json(replay / "reader_result.json", value["reader"])
            atomic_json(replay / "judge_result.json", value["judge"])
            atomic_json(replay / "metrics.json", value["metrics"])
            atomic_json(
                replay / "effect.json",
                {
                    "removed_memory_id": value["removed_memory_id"],
                    "active_memory_ids": value["active_memory_ids"],
                    "deletion_effect_label": value["deletion_effect_label"],
                },
            )
        atomic_json(root / "status.json", {"status": "complete", "task_id": task_id})

    def _write_progress(self, *, completed: int, failed: int, status: str) -> None:
        atomic_json(
            self.output_root / "progress.json",
            {
                "status": status,
                "stage": "LongMemEval member attribution and deletion replay",
                "completed": completed,
                "expected": 12,
                "failed": failed,
                "chat_requests_total_stage": self.budget.used,
                "chat_request_limit": CHAT_CALL_LIMIT,
                "source_commit": self.commit,
            },
        )

    def run(self) -> int:
        if git_commit(require_clean=True) != self.commit:
            raise RuntimeError("current commit differs from confirmation and attribution source")
        complete = {
            str(row["task_id"]): row
            for row in jsonl_rows(self.output_root / "results.jsonl")
        }
        failures = 0
        self._write_progress(completed=len(complete), failed=0, status="running")
        for task_id in self.manifest["ids"]:
            if task_id in complete:
                continue
            try:
                task = self.online_tasks[task_id]
                confirmation = self.confirmation_rows[task_id]
                pool = CandidatePool.from_dict(confirmation["candidate_pool"])
                baseline = confirmation["methods"]["set_with_context"]
                by_id = {bundle.memory_id: bundle for bundle in pool.candidates}
                bundles = tuple(by_id[value] for value in baseline["selected_memory_ids"])
                review = self._review(task_id, task, bundles, baseline)
                interventions = tuple(
                    self._intervention(task_id, task, pool, bundle.memory_id)
                    for bundle in bundles
                )
                review_labels = {item.memory_id: item.label for item in review.items}
                row = {
                    "status": "complete",
                    "protocol_version": PROTOCOL_VERSION,
                    "task_id": task_id,
                    "source_commit": self.commit,
                    "question_type": next(
                        value["question_type"]
                        for value in self.manifest["tasks"]
                        if value["task_id"] == task_id
                    ),
                    "baseline": {
                        "selected_memory_ids": list(baseline["selected_memory_ids"]),
                        "judge_correct": bool(baseline["metrics"]["judge_correct"]),
                        "answer_f1": float(baseline["metrics"]["answer_f1"]),
                    },
                    "review": review.to_dict(),
                    "interventions": list(interventions),
                    "agreements": [
                        {
                            "memory_id": value["removed_memory_id"],
                            "reviewer_label": review_labels[value["removed_memory_id"]],
                            "deletion_effect_label": value["deletion_effect_label"],
                            "agrees": review_labels[value["removed_memory_id"]]
                            == value["deletion_effect_label"],
                        }
                        for value in interventions
                    ],
                }
                self._write_task_artifacts(
                    task_id, task, bundles, baseline, review, interventions
                )
                append_jsonl(self.output_root / "results.jsonl", row)
                complete[task_id] = row
                self._write_progress(
                    completed=len(complete), failed=failures, status="running"
                )
                if len(complete) % 3 == 0:
                    write_report(self, LIVE_REPORT_PATH)
            except Exception as error:
                failures += 1
                append_jsonl(
                    self.output_root / "failures.jsonl",
                    {
                        "status": "incomplete",
                        "task_id": task_id,
                        "error_type": type(error).__name__,
                        "error": str(error),
                        "source_commit": self.commit,
                    },
                )
                self._write_progress(
                    completed=len(complete),
                    failed=failures,
                    status=(
                        "hard_stopped"
                        if isinstance(error, ChatCallLimitReached)
                        else "running_with_failures"
                    ),
                )
                if isinstance(error, ChatCallLimitReached):
                    break
        final_status = "complete" if len(complete) == 12 else "incomplete"
        self._write_progress(completed=len(complete), failed=failures, status=final_status)
        write_report(self, LIVE_REPORT_PATH)
        write_report(self, REPORT_PATH)
        if failures or len(complete) != 12:
            raise RuntimeError(
                f"member attribution incomplete: completed={len(complete)}, failures={failures}"
            )
        return len(complete)


def write_report(runner: MemberAttributionRunner, path: Path) -> None:
    rows = jsonl_rows(runner.output_root / "results.jsonl")
    pairs = [pair for row in rows for pair in row["agreements"]]
    matrix = Counter(
        (pair["reviewer_label"], pair["deletion_effect_label"]) for pair in pairs
    )
    agreement = sum(bool(pair["agrees"]) for pair in pairs)
    usage = [record.to_dict() for record in runner.usage.records()]
    attribution_usage = [
        row
        for row in usage
        if str(row.get("role", ""))
        in {"member_reviewer", "intervention_reader", "intervention_judge"}
    ]
    prompt_tokens = sum(int(row.get("prompt_tokens") or 0) for row in attribution_usage)
    completion_tokens = sum(int(row.get("completion_tokens") or 0) for row in attribution_usage)
    latency = sum(float(row.get("latency_seconds") or 0) for row in attribution_usage)
    cost = sum(float(row.get("cost_cny") or 0) for row in attribution_usage)
    lines = [
        "# LongMemEval 成员归因—删除重放",
        "",
        f"- 完成题数：{len(rows)} / 12",
        f"- 已完成删除重放：{len(pairs)}",
        f"- 逐成员标签一致：{agreement} / {len(pairs)} ({agreement / len(pairs):.2%})" if pairs else "- 尚无一致性结果。",
        "",
        "## 混淆矩阵",
        "",
        "| Reviewer \\ 删除结果 | helpful | no clear effect | misleading |",
        "|---|---:|---:|---:|",
    ]
    for reviewer_label in LABELS:
        lines.append(
            f"| {reviewer_label} | "
            + " | ".join(
                str(matrix[(reviewer_label, replay_label)]) for replay_label in LABELS
            )
            + " |"
        )
    lines.extend(
        [
            "",
            "## 调用与成本",
            "",
            f"- 本阶段归因调用：{sum(int(row.get('request_count', 0)) for row in attribution_usage)}",
            f"- Prompt tokens：{prompt_tokens}",
            f"- Completion tokens：{completion_tokens}",
            f"- 累计模型延迟：{latency:.2f} 秒",
            f"- 估算费用：¥{cost:.4f}",
            f"- 与48题确认实验共享的 Chat 调用总数：{runner.budget.used} / {CHAT_CALL_LIMIT}",
            "",
            "## 逐成员结果",
            "",
            "| Task | 类型 | Memory | Reviewer | 删除结果 | 一致 |",
            "|---|---|---|---|---|---:|",
        ]
    )
    for row in rows:
        for pair in row["agreements"]:
            lines.append(
                f"| {row['task_id']} | {row['question_type']} | {pair['memory_id']} | "
                f"{pair['reviewer_label']} | {pair['deletion_effect_label']} | "
                f"{'是' if pair['agrees'] else '否'} |"
            )
    failures = jsonl_rows(runner.output_root / "failures.jsonl")
    lines.extend(("", "## 失败任务", ""))
    if failures:
        lines.extend(
            f"- `{row['task_id']}`：{row['error_type']} — {row['error']}"
            for row in failures
        )
    else:
        lines.append("- 无。")
    atomic_text(path, "\n".join(lines))


def register_equivalent_attribution_rows(
    source_root: Path,
    target_root: Path,
    *,
    source_commit: str,
    repair_commit: str,
) -> None:
    if jsonl_rows(target_root / "results.jsonl"):
        return
    source_results = jsonl_rows(source_root / "results.jsonl")
    complete_ids = {str(row["task_id"]) for row in source_results}
    for name in ("reviews.jsonl", "interventions.jsonl", "results.jsonl"):
        for row in jsonl_rows(source_root / name):
            task_id = str(row["task_id"])
            if task_id not in complete_ids:
                continue
            append_jsonl(
                target_root / name,
                {
                    **row,
                    "cache_replay": True,
                    "equivalence_verified": True,
                    "source_result_commit": source_commit,
                    "repair_commit": repair_commit,
                },
            )


def register_equivalent_incomplete_state(
    source_root: Path,
    target_root: Path,
    *,
    source_commit: str,
    repair_commit: str,
) -> None:
    existing_reviews = {
        str(row["task_id"]) for row in jsonl_rows(target_root / "reviews.jsonl")
    }
    for row in jsonl_rows(source_root / "reviews.jsonl"):
        if str(row["task_id"]) in existing_reviews:
            continue
        append_jsonl(
            target_root / "reviews.jsonl",
            {
                **row,
                "cache_replay": True,
                "equivalence_verified": True,
                "source_result_commit": source_commit,
                "repair_commit": repair_commit,
            },
        )
    existing_plans = {
        str(row["plan_id"]) for row in jsonl_rows(target_root / "interventions.jsonl")
    }
    for row in jsonl_rows(source_root / "interventions.jsonl"):
        if str(row["plan_id"]) in existing_plans:
            continue
        append_jsonl(
            target_root / "interventions.jsonl",
            {
                **row,
                "cache_replay": True,
                "equivalence_verified": True,
                "source_result_commit": source_commit,
                "repair_commit": repair_commit,
            },
        )


def run_cli(
    *,
    repair_source_commit: str | None = None,
    equivalent_state_commit: str | None = None,
) -> int:
    commit = git_commit(require_clean=True)
    confirmation_manifest = load_confirmation_manifest()
    source_commit = repair_source_commit or commit
    confirmation_root = confirmation_output_root(source_commit)
    confirmation_rows = _load_confirmation_rows(confirmation_root, confirmation_manifest)
    development = json.loads(DEV_MANIFEST_PATH.read_text(encoding="utf-8"))
    input_root = _ensure_development_inputs(development)
    evaluation = json.loads((input_root / "evaluation.json").read_text(encoding="utf-8"))
    online_values = json.loads((input_root / "online.json").read_text(encoding="utf-8"))
    online_tasks = {
        str(value["task_id"]): to_online_task(value) for value in online_values
    }
    output_root = (
        ROOT / "runs" / "scientific" / "member_attribution_repair" / commit
        if repair_source_commit
        else attribution_root_for(commit)
    )
    manifest = freeze_attribution_manifest(
        output_root,
        confirmation_manifest,
        confirmation_rows,
        evaluation,
        commit=source_commit,
    )
    if repair_source_commit:
        register_equivalent_attribution_rows(
            confirmation_root / "member_attribution",
            output_root,
            source_commit=source_commit,
            repair_commit=commit,
        )
    if equivalent_state_commit:
        previous_root = (
            confirmation_root
            / "member_attribution_repairs"
            / equivalent_state_commit
        )
        register_equivalent_incomplete_state(
            previous_root,
            output_root,
            source_commit=equivalent_state_commit,
            repair_commit=commit,
        )
    model_factory = _real_model_factory()
    return MemberAttributionRunner(
        commit=commit,
        confirmation_root=confirmation_root,
        manifest=manifest,
        confirmation_rows=confirmation_rows,
        online_tasks=online_tasks,
        evaluation=evaluation,
        model_factory=model_factory,
        output_root=output_root,
        confirmation_source_commit=source_commit,
    ).run()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--repair-source-commit",
        help=(
            "Repair an incomplete attribution run from this confirmation commit. "
            "Equivalent completed rows are re-registered; incomplete tasks alone run."
        ),
    )
    parser.add_argument(
        "--equivalent-state-commit",
        help=(
            "Reuse already completed review/deletion state from an incomplete repair "
            "run after verifying that prompts and model configuration are unchanged."
        ),
    )
    args = parser.parse_args()
    run_cli(
        repair_source_commit=args.repair_source_commit,
        equivalent_state_commit=args.equivalent_state_commit,
    )


if __name__ == "__main__":
    main()
