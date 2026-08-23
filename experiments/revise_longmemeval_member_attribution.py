from __future__ import annotations

import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from statistics import mean
from typing import Any, Mapping, Sequence

from experience_control.audit import DEFAULT_F1_TOLERANCE, assess_delete_effect
from experience_control.core import CandidatePool, ContextState, ReaderResult, ValidationEvidence
from experience_control.evaluation import RoleTrackedMarkdownModel, UsageRecorder
from experience_control.feedback.member_contribution_reviewer import (
    PROMPT_VERSION as REVIEWER_PROMPT_VERSION,
    MemberContributionItem,
    MemberContributionReview,
    MemberContributionReviewer,
)
from experience_control.reporting.task_artifacts import atomic_json, atomic_text
from experience_control.storage import CachedMarkdownModel
from experiments.run_longmemeval_context_confirmation import DEV_MANIFEST_PATH
from experiments.run_longmemeval_context_mvp import (
    ChatBudget,
    PricedBudgetedMarkdownModel,
    _ensure_development_inputs,
    _messages_markdown,
    _real_model_factory,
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


PROTOCOL_VERSION = "longmemeval-member-attribution-revision-v2"
SOURCE_CONFIRMATION_COMMIT = "2abf0aae9788963230dedacd4271ae988032254d"
SOURCE_ATTRIBUTION_COMMIT = "a268c3a32c4fc5384608a507f7b5ab0be0ec84a4"
REVIEWER_CHAT_LIMIT = 36
REPORT_PATH = ROOT / "reports" / "LongMemEval_成员归因定义修正与复核.md"
LABELS = ("helpful", "no clear effect", "misleading")


def output_root_for(commit: str) -> Path:
    return ROOT / "runs" / "scientific" / "member_attribution_revision" / commit


def source_confirmation_root() -> Path:
    return (
        ROOT
        / "runs"
        / "scientific"
        / "context_confirmation"
        / SOURCE_CONFIRMATION_COMMIT
        / "dev48"
    )


def source_attribution_root() -> Path:
    return (
        ROOT
        / "runs"
        / "scientific"
        / "member_attribution_repair"
        / SOURCE_ATTRIBUTION_COMMIT
    )


def _context_state(value: Mapping[str, Any]) -> ContextState:
    return ContextState(
        task_id=str(value["task_id"]),
        domain=str(value["domain"]),
        language=str(value["language"]),
        temporal_anchor=(
            None if value.get("temporal_anchor") is None else str(value["temporal_anchor"])
        ),
        task_intent=str(value["task_intent"]),
        target_entities=tuple(str(item) for item in value.get("target_entities", ())),
        constraints=dict(value.get("constraints", {})),
        environment_features=dict(value.get("environment_features", {})),
        agent_features=dict(value.get("agent_features", {})),
        context_version=str(value["context_version"]),
    )


def _evidence_recall(metrics: Mapping[str, Any]) -> float | None:
    turn = metrics.get("turn_evidence_recall")
    if turn is not None:
        return float(turn)
    session = metrics.get("session_evidence_recall")
    return None if session is None else float(session)


def _classification_metrics(pairs: Sequence[tuple[str, str]]) -> dict[str, Any]:
    if not pairs:
        return {
            "n": 0,
            "accuracy": None,
            "macro_f1": None,
            "balanced_accuracy": None,
            "confusion": {},
        }
    confusion = Counter(pairs)
    f1_values = []
    recall_values = []
    for label in LABELS:
        true_positive = confusion[(label, label)]
        false_positive = sum(confusion[(actual, label)] for actual in LABELS if actual != label)
        false_negative = sum(confusion[(label, predicted)] for predicted in LABELS if predicted != label)
        denominator = 2 * true_positive + false_positive + false_negative
        f1_values.append(0.0 if denominator == 0 else 2 * true_positive / denominator)
        actual_count = sum(confusion[(label, predicted)] for predicted in LABELS)
        if actual_count:
            recall_values.append(true_positive / actual_count)
    return {
        "n": len(pairs),
        "accuracy": sum(actual == predicted for actual, predicted in pairs) / len(pairs),
        "macro_f1": mean(f1_values),
        "balanced_accuracy": mean(recall_values),
        "confusion": {
            actual: {predicted: confusion[(actual, predicted)] for predicted in LABELS}
            for actual in LABELS
        },
    }


class MemberAttributionRevision:
    def __init__(
        self,
        *,
        commit: str,
        confirmation_root: Path,
        attribution_root: Path,
        online_tasks: Mapping[str, Any],
        model_factory,
        output_root: Path | None = None,
        report_path: Path = REPORT_PATH,
    ):
        self.commit = commit
        self.confirmation_root = Path(confirmation_root)
        self.attribution_root = Path(attribution_root)
        self.output_root = Path(output_root or output_root_for(commit))
        self.online_tasks = online_tasks
        self.model_factory = model_factory
        self.report_path = Path(report_path)
        self.manifest = json.loads(
            (self.attribution_root / "manifest.json").read_text(encoding="utf-8")
        )
        self.source_results = {
            str(row["task_id"]): row
            for row in jsonl_rows(self.attribution_root / "results.jsonl")
            if row.get("status") == "complete"
        }
        self.confirmation_rows = {
            str(row["task_id"]): row
            for row in jsonl_rows(self.confirmation_root / "results.jsonl")
            if row.get("status") == "complete"
        }
        self.source_interventions = jsonl_rows(
            self.attribution_root / "interventions.jsonl"
        )
        expected = tuple(str(item) for item in self.manifest.get("ids", ()))
        if len(expected) != 12 or set(expected) != set(self.source_results):
            raise ValueError("revised attribution requires the frozen 12 completed tasks")
        if len(self.source_interventions) != 31:
            raise ValueError("revised attribution requires all 31 existing deletion replays")
        if not set(expected).issubset(self.confirmation_rows):
            raise ValueError("confirmation rows are incomplete for revised attribution")
        self.output_root.mkdir(parents=True, exist_ok=True)
        self.usage = UsageRecorder(self.output_root / "usage.jsonl")
        self.budget = ChatBudget(self.usage, REVIEWER_CHAT_LIMIT)
        atomic_json(
            self.output_root / "config.json",
            {
                "protocol_version": PROTOCOL_VERSION,
                "git_commit": commit,
                "source_confirmation_commit": SOURCE_CONFIRMATION_COMMIT,
                "source_attribution_commit": SOURCE_ATTRIBUTION_COMMIT,
                "f1_tolerance": DEFAULT_F1_TOLERANCE,
                "model_id": MODEL_ID,
                "temperature": TEMPERATURE,
                "reviewer_prompt_version": REVIEWER_PROMPT_VERSION,
                "reviewer_chat_limit": REVIEWER_CHAT_LIMIT,
                "prohibited_roles": ["reader", "judge"],
            },
        )
        atomic_text(self.output_root / "git_commit.txt", commit)
        atomic_text(self.output_root / "protocol_version.txt", PROTOCOL_VERSION)

    def _observations(self) -> tuple[dict[str, Any], ...]:
        path = self.output_root / "revised_observed_labels.jsonl"
        existing = {
            str(row["validation_id"]): row for row in jsonl_rows(path)
        }
        for intervention in self.source_interventions:
            validation_id = str(intervention["plan_id"])
            if validation_id in existing:
                continue
            task_id = str(intervention["task_id"])
            baseline = self.confirmation_rows[task_id]["methods"]["set_with_context"]
            baseline_metrics = baseline["metrics"]
            deletion_metrics = intervention["metrics"]
            context = _context_state(self.confirmation_rows[task_id]["context"])
            assessment = assess_delete_effect(
                baseline_correct=bool(baseline_metrics["judge_correct"]),
                baseline_f1=float(baseline_metrics["answer_f1"]),
                deletion_correct=bool(deletion_metrics["judge_correct"]),
                deletion_f1=float(deletion_metrics["answer_f1"]),
            )
            before_hit = _evidence_recall(baseline_metrics)
            after_hit = _evidence_recall(deletion_metrics)
            evidence = ValidationEvidence(
                validation_id=validation_id,
                validation_type="deletion",
                task_id=task_id,
                participant_memory_ids=(str(intervention["removed_memory_id"]),),
                context_hash=context.context_hash(),
                verdict=assessment.verdict,
                metric_changes={
                    "judge_delta": float(assessment.judge_after) - float(assessment.judge_before),
                    "f1_delta": assessment.f1_delta,
                    "evidence_hit_delta": (
                        0.0 if before_hit is None or after_hit is None else after_hit - before_hit
                    ),
                },
                reader_cache_keys=tuple(
                    str(value)
                    for value in (
                        baseline["reader"].get("cache_key"),
                        intervention["reader"].get("cache_key"),
                    )
                    if value
                ),
                judge_cache_keys=tuple(
                    str(value)
                    for value in (
                        baseline["judge"].get("cache_key"),
                        intervention["judge"].get("cache_key"),
                    )
                    if value
                ),
                judge_before=assessment.judge_before,
                judge_after=assessment.judge_after,
                f1_before=assessment.f1_before,
                f1_after=assessment.f1_after,
                evidence_hit_before=before_hit,
                evidence_hit_after=after_hit,
                rationale=assessment.rationale,
                context_state=dict(self.confirmation_rows[task_id]["context"]),
            )
            row = {
                "validation_id": validation_id,
                "task_id": task_id,
                "removed_memory_id": str(intervention["removed_memory_id"]),
                "old_definition_label": str(intervention["deletion_effect_label"]),
                "revised_label": assessment.label,
                "validation_evidence": evidence.canonical_dict(),
                "source_reader_and_judge_reused": True,
            }
            append_jsonl(path, row)
            existing[validation_id] = row
        return tuple(existing[str(row["plan_id"])] for row in self.source_interventions)

    def _review(self, task_id: str) -> MemberContributionReview:
        path = self.output_root / "revised_reviewer_results.jsonl"
        existing = {
            str(row["task_id"]): row for row in jsonl_rows(path)
        }
        if task_id in existing:
            value = existing[task_id]["review"]
            return MemberContributionReview(
                tuple(MemberContributionItem(**item) for item in value["items"]),
                str(value["raw_markdown"]),
                tuple(value.get("raw_attempts", ())),
                str(value.get("prompt_version", REVIEWER_PROMPT_VERSION)),
            )
        task = self.online_tasks[task_id]
        confirmation = self.confirmation_rows[task_id]
        baseline = confirmation["methods"]["set_with_context"]
        pool = CandidatePool.from_dict(confirmation["candidate_pool"])
        by_id = {bundle.memory_id: bundle for bundle in pool.candidates}
        bundles = tuple(by_id[value] for value in baseline["selected_memory_ids"])
        reader_result = ReaderResult(
            answer=str(baseline["reader"]["answer"]),
            cited_memory_ids=tuple(baseline["reader"].get("cited_memory_ids", ())),
            rationale=str(baseline["reader"].get("rationale", "")),
            raw_response=str(baseline["reader"].get("raw_response", "")),
        )
        context = _context_state(confirmation["context"])
        messages = MemberContributionReviewer.render_messages(
            build_task_brief(task),
            bundles,
            reader_result,
            result_correct=bool(baseline["metrics"]["judge_correct"]),
            context_state=context,
        )
        task_root = self.output_root / "tasks" / task_id
        atomic_text(task_root / "reviewer_prompt.md", _messages_markdown(messages))
        tracked = RoleTrackedMarkdownModel(
            PricedBudgetedMarkdownModel(
                self.model_factory(task_id, "member_reviewer_revision"), self.budget
            ),
            task_id=task_id,
            role="member_reviewer_revision",
            usage_recorder=self.usage,
            evidence_target="LongMemEval revised member attribution",
        )
        cached = CachedMarkdownModel(
            tracked,
            self.output_root / "raw_trace.jsonl",
            model_id=MODEL_ID,
            prompt_version=REVIEWER_PROMPT_VERSION,
        )
        review = MemberContributionReviewer(
            cached, temperature=TEMPERATURE, max_parse_retries=2
        ).review(
            build_task_brief(task),
            bundles,
            reader_result,
            result_correct=bool(baseline["metrics"]["judge_correct"]),
            context_state=context,
        )
        row = {
            "task_id": task_id,
            "review": review.to_dict(),
            "reviewer_cache_keys": list(cached.keys_used),
            "reviewer_cache_hits": list(cached.cache_hits),
        }
        append_jsonl(path, row)
        atomic_text(task_root / "reviewer_response.md", review.raw_markdown)
        atomic_json(task_root / "reviewer_result.json", row)
        return review

    def _comparison(
        self,
        observations: Sequence[Mapping[str, Any]],
        revised_reviews: Mapping[str, MemberContributionReview],
    ) -> dict[str, Any]:
        old_predictions = {
            task_id: {
                str(item["memory_id"]): str(item["label"])
                for item in row["review"]["items"]
            }
            for task_id, row in self.source_results.items()
        }
        new_predictions = {
            task_id: {item.memory_id: item for item in review.items}
            for task_id, review in revised_reviews.items()
        }
        old_vs_old = []
        old_vs_revised = []
        revised_vs_revised = []
        confidence_rows = []
        per_member = []
        for observation in observations:
            task_id = str(observation["task_id"])
            memory_id = str(observation["removed_memory_id"])
            old_truth = str(observation["old_definition_label"])
            revised_truth = observation.get("revised_label")
            old_prediction = old_predictions[task_id][memory_id]
            new_item = new_predictions.get(task_id, {}).get(memory_id)
            new_prediction = None if new_item is None else new_item.label
            old_vs_old.append((old_truth, old_prediction))
            if revised_truth is not None:
                old_vs_revised.append((str(revised_truth), old_prediction))
                if new_item is not None:
                    revised_vs_revised.append((str(revised_truth), new_item.label))
                    confidence_rows.append(
                        (new_item.confidence, new_item.label == revised_truth)
                    )
            per_member.append(
                {
                    "task_id": task_id,
                    "memory_id": memory_id,
                    "old_truth": old_truth,
                    "revised_truth": revised_truth,
                    "verdict": observation["validation_evidence"]["verdict"],
                    "old_reviewer": old_prediction,
                    "revised_reviewer": new_prediction,
                    "revised_evidence_sufficient": (
                        None if new_item is None else new_item.evidence_sufficient
                    ),
                    "revised_confidence": None if new_item is None else new_item.confidence,
                    "judge_before": observation["validation_evidence"]["judge_before"],
                    "judge_after": observation["validation_evidence"]["judge_after"],
                    "f1_before": observation["validation_evidence"]["f1_before"],
                    "f1_after": observation["validation_evidence"]["f1_after"],
                    "rationale": observation["validation_evidence"]["rationale"],
                }
            )
        changed = [
            row
            for row in per_member
            if row["revised_truth"] is None or row["old_truth"] != row["revised_truth"]
        ]
        return {
            "old_reviewer_vs_old_definition": _classification_metrics(old_vs_old),
            "old_reviewer_vs_revised_truth": _classification_metrics(old_vs_revised),
            "revised_reviewer_vs_revised_truth": _classification_metrics(
                revised_vs_revised
            ),
            "old_definition_changed_or_became_inconclusive": len(changed),
            "confidence": {
                "n": len(confidence_rows),
                "brier": (
                    None
                    if not confidence_rows
                    else mean((confidence - float(correct)) ** 2 for confidence, correct in confidence_rows)
                ),
                "mean_when_correct": (
                    None
                    if not any(correct for _, correct in confidence_rows)
                    else mean(confidence for confidence, correct in confidence_rows if correct)
                ),
                "mean_when_incorrect": (
                    None
                    if not any(not correct for _, correct in confidence_rows)
                    else mean(confidence for confidence, correct in confidence_rows if not correct)
                ),
            },
            "per_member": per_member,
        }

    def _write_outputs(
        self,
        observations: Sequence[Mapping[str, Any]],
        revised_reviews: Mapping[str, MemberContributionReview],
    ) -> None:
        verdicts = Counter(
            str(row["validation_evidence"]["verdict"]) for row in observations
        )
        scenarios = Counter()
        for row in observations:
            evidence = row["validation_evidence"]
            before = bool(evidence["judge_before"])
            after = bool(evidence["judge_after"])
            scenarios[
                "correct_to_wrong"
                if before and not after
                else "wrong_to_correct"
                if not before and after
                else "both_correct"
                if before and after
                else "both_wrong"
            ] += 1
        coverage = {
            "total": len(observations),
            "decidable": len(observations) - verdicts["inconclusive"],
            "inconclusive": verdicts["inconclusive"],
            "coverage_rate": (
                0.0
                if not observations
                else (len(observations) - verdicts["inconclusive"]) / len(observations)
            ),
            "verdict_counts": dict(verdicts),
            "scenario_counts": dict(scenarios),
            "f1_tolerance": DEFAULT_F1_TOLERANCE,
        }
        comparison = self._comparison(observations, revised_reviews)
        atomic_json(self.output_root / "validation_coverage.json", coverage)
        atomic_json(self.output_root / "member_attribution_comparison.json", comparison)
        self._write_report(coverage, comparison)

    def _write_report(
        self, coverage: Mapping[str, Any], comparison: Mapping[str, Any]
    ) -> None:
        old = comparison["old_reviewer_vs_revised_truth"]
        revised = comparison["revised_reviewer_vs_revised_truth"]
        usage = self.usage.records()
        roles = {record.role for record in usage}
        if roles.difference({"member_reviewer_revision"}):
            raise RuntimeError(f"revision created prohibited model roles: {sorted(roles)}")
        request_count = sum(record.request_count for record in usage)
        prompt_tokens = sum(record.prompt_tokens or 0 for record in usage)
        completion_tokens = sum(record.completion_tokens or 0 for record in usage)
        latency = sum(record.latency_seconds for record in usage)
        cost_values = [record.cost_cny for record in usage]
        cost = None if any(value is None for value in cost_values) else sum(value or 0.0 for value in cost_values)
        def metric(value: object) -> str:
            return "—" if value is None else f"{float(value):.4f}"

        lines = [
            "# LongMemEval 成员归因定义修正与复核",
            "",
            "- 复用既有 12 题、31 个删除重放的 Reader/Judge 结果；本次未调用 Reader 或 Judge。",
            f"- 删除效应 F1 容差固定为 {DEFAULT_F1_TOLERANCE:.2f}，未根据结果调参。",
            "- Reviewer 仍使用 helpful / no clear effect / misleading 三分类；inconclusive 仅表示删除重放不能提供可靠真值。",
            "",
            "## 验证覆盖",
            "",
            f"- 可判定：{coverage['decidable']}/{coverage['total']} ({coverage['coverage_rate']:.2%})。",
            f"- Inconclusive：{coverage['inconclusive']}。",
            f"- 结果场景：{coverage['scenario_counts']}。",
            "",
            "## Reviewer 与修订真值",
            "",
            "| Reviewer | N | Accuracy | Macro F1 | Balanced Accuracy |",
            "|---|---:|---:|---:|---:|",
            f"| 旧 Prompt | {old['n']} | {metric(old['accuracy'])} | {metric(old['macro_f1'])} | {metric(old['balanced_accuracy'])} |",
            f"| 修订 Prompt | {revised['n']} | {metric(revised['accuracy'])} | {metric(revised['macro_f1'])} | {metric(revised['balanced_accuracy'])} |",
            "",
            "### 修订 Reviewer 混淆矩阵",
            "",
            "| 实际 \\ 预测 | helpful | no clear effect | misleading |",
            "|---|---:|---:|---:|",
            *[
                f"| {actual} | "
                + " | ".join(
                    str(revised["confusion"].get(actual, {}).get(predicted, 0))
                    for predicted in LABELS
                )
                + " |"
                for actual in LABELS
            ],
            "",
            f"旧删除定义发生标签变化或转为 inconclusive：{comparison['old_definition_changed_or_became_inconclusive']} / {coverage['total']}。",
            "",
            "## 置信度",
            "",
            f"- Brier：{comparison['confidence']['brier'] if comparison['confidence']['brier'] is not None else '—'}。",
            f"- 判断正确时平均置信度：{comparison['confidence']['mean_when_correct'] if comparison['confidence']['mean_when_correct'] is not None else '—'}。",
            f"- 判断错误时平均置信度：{comparison['confidence']['mean_when_incorrect'] if comparison['confidence']['mean_when_incorrect'] is not None else '—'}。",
            "",
            "## 调用与成本",
            "",
            f"- Reviewer 请求：{request_count}；Prompt tokens：{prompt_tokens}；Completion tokens：{completion_tokens}。",
            f"- 累计模型延迟：{latency:.2f} 秒；费用：{'未提供' if cost is None else f'¥{cost:.4f}'}。",
            "- Reader 请求：0；Judge 请求：0。",
            "",
            "## 逐成员索引",
            "",
            "| Task | Memory | 旧真值 | 修订真值 | Verdict | 旧 Reviewer | 修订 Reviewer | 证据充分 | 置信度 |",
            "|---|---|---|---|---|---|---|---:|---:|",
        ]
        for row in comparison["per_member"]:
            lines.append(
                f"| {row['task_id']} | {row['memory_id']} | {row['old_truth']} | "
                f"{row['revised_truth'] or '—'} | {row['verdict']} | {row['old_reviewer']} | "
                f"{row['revised_reviewer'] or '—'} | {row['revised_evidence_sufficient']} | "
                f"{row['revised_confidence'] if row['revised_confidence'] is not None else '—'} |"
            )
        conflicts = [
            row for row in comparison["per_member"] if row["verdict"] == "inconclusive"
        ]
        lines.extend(("", "## 典型冲突案例", ""))
        if conflicts:
            for row in conflicts[:5]:
                lines.append(
                    f"- `{row['task_id']}` / `{row['memory_id']}`：Judge "
                    f"{int(row['judge_before'])}→{int(row['judge_after'])}，F1 "
                    f"{row['f1_before']:.4f}→{row['f1_after']:.4f}；{row['rationale']}"
                )
        else:
            lines.append("- 无。")
        atomic_text(self.report_path, "\n".join(lines))

    def run(self) -> int:
        if git_commit(require_clean=True) != self.commit:
            raise RuntimeError("current commit differs from attribution revision run")
        observations = self._observations()
        revised_reviews: dict[str, MemberContributionReview] = {}
        failures = 0
        for task_id in self.manifest["ids"]:
            try:
                revised_reviews[str(task_id)] = self._review(str(task_id))
            except Exception as error:
                failures += 1
                append_jsonl(
                    self.output_root / "failures.jsonl",
                    {
                        "task_id": str(task_id),
                        "error_type": type(error).__name__,
                        "error": str(error),
                    },
                )
            atomic_json(
                self.output_root / "progress.json",
                {
                    "status": "running" if failures == 0 else "running_with_failures",
                    "completed": len(revised_reviews),
                    "expected": 12,
                    "failed": failures,
                    "reviewer_requests": self.budget.used,
                    "reviewer_request_limit": REVIEWER_CHAT_LIMIT,
                },
            )
        self._write_outputs(observations, revised_reviews)
        complete = len(revised_reviews) == 12 and failures == 0
        atomic_json(
            self.output_root / "progress.json",
            {
                "status": "complete" if complete else "incomplete",
                "completed": len(revised_reviews),
                "expected": 12,
                "failed": failures,
                "reviewer_requests": self.budget.used,
                "reviewer_request_limit": REVIEWER_CHAT_LIMIT,
            },
        )
        return 0 if complete else 1


def run_cli() -> int:
    commit = git_commit(require_clean=True)
    development = json.loads(DEV_MANIFEST_PATH.read_text(encoding="utf-8"))
    input_root = _ensure_development_inputs(development)
    online_values = json.loads((input_root / "online.json").read_text(encoding="utf-8"))
    online_tasks = {
        str(value["task_id"]): to_online_task(value) for value in online_values
    }
    return MemberAttributionRevision(
        commit=commit,
        confirmation_root=source_confirmation_root(),
        attribution_root=source_attribution_root(),
        online_tasks=online_tasks,
        model_factory=_real_model_factory(),
    ).run()


if __name__ == "__main__":
    raise SystemExit(run_cli())
