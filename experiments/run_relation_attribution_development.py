from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from dataclasses import asdict
from pathlib import Path
from statistics import mean
from time import perf_counter
from typing import Any, Mapping, Sequence

from adapters.context.longmemeval import LongMemEvalContextAdapter
from experience_control.audit import ContextPreservingInterventionValidator
from experience_control.context import ContextBuilder
from experience_control.core import CandidatePool, MemoryBundle, OnlineTask, ReaderResult
from experience_control.core.usage_rules import RelationClaim, RuleCondition, SetContributionReview
from experience_control.evaluation import JudgeRunner, RoleTrackedMarkdownModel, UsageRecorder, answer_f1
from experience_control.feedback import (
    CONTEXTUAL_PROMPT_VERSION,
    ContentCachedSetContributionReviewer,
    SetContributionReviewer,
)
from experience_control.reader import CONTEXTUAL_READER_PROMPT_VERSION, ContentCachedReader
from experience_control.reporting.task_artifacts import atomic_json, atomic_text
from experience_control.storage import CachedMarkdownModel
from experiments.run_longmemeval_context_mvp import (
    JUDGE_PROMPT_VERSION,
    _ensure_development_inputs,
    _real_model_factory,
    _reference_sources,
    _selected_sources,
    build_task_brief,
)
from experiments.run_longmemeval_contextual_set import PROTOCOL as SELECTION_PROTOCOL
from experiments.scientific_common import (
    MODEL_ID,
    ROOT,
    TEMPERATURE,
    append_jsonl,
    canonical_hash,
    git_commit,
    jsonl_rows,
    load_manifest,
    longmemeval_formal_output_root,
    scientific_input_root,
    to_online_task,
)


PROTOCOL = "longmemeval-relation-attribution-development-v1"
MANIFEST_PATH = ROOT / "manifests" / "longmemeval_relation_attribution_dev.json"
REPORT_PATH = ROOT / "reports" / "LongMemEval_成员关系归因开发实验.md"
LIVE_REPORT_PATH = ROOT / "reports" / "live" / "LongMemEval_归因进度.md"
MAX_TASKS = 18


def output_root_for(commit: str) -> Path:
    return ROOT / "runs" / "scientific" / "relation_attribution_development" / commit


def _selection_claims(method: Mapping[str, Any]) -> tuple[dict[str, Any], ...]:
    trace = method["selection_trace"]
    values = []
    for source in (
        trace.get("base_contextual_selection", {}).get("relation_claims", ()),
        trace.get("result", {}).get("relation_claims", ()),
        trace.get("relation_claims", ()),
    ):
        for claim in source:
            key = canonical_hash(claim)
            if all(canonical_hash(value) != key for value in values):
                values.append(dict(claim))
    return tuple(values)


def _relation_claim_objects(method: Mapping[str, Any]) -> tuple[RelationClaim, ...]:
    return tuple(
        RelationClaim(
            participant_memory_ids=tuple(str(value) for value in claim["participant_memory_ids"]),
            relation_type=str(claim["relation_type"]),
            context_conditions=tuple(
                RuleCondition.from_dict(value)
                for value in claim.get("context_conditions", ())
            ),
            confidence=float(claim["confidence"]),
            rationale=str(claim["rationale"]),
        )
        for claim in _selection_claims(method)
    )


def freeze_development_manifest(
    *,
    selection_commit: str,
    selection_rows: Sequence[Mapping[str, Any]],
    development_manifest: Mapping[str, Any],
    evaluation: Mapping[str, Mapping[str, Any]],
    path: Path = MANIFEST_PATH,
) -> dict[str, Any]:
    rows = {str(row["task_id"]): row for row in selection_rows}
    if len(rows) != 60 or set(rows) != set(development_manifest["ids"]):
        raise ValueError("relation development manifest requires all 60 selection rows")
    config_hashes = {str(row["config_hash"]) for row in rows.values()}
    if len(config_hashes) != 1 or any(
        row.get("protocol") != SELECTION_PROTOCOL
        or row.get("git_commit") != selection_commit
        or row.get("status") != "complete"
        for row in rows.values()
    ):
        raise ValueError("selection source mixes commits, configurations, or protocols")
    eligible = []
    for task_id in development_manifest["ids"]:
        method = rows[task_id]["methods"]["contextual_verified"]
        selected = tuple(method["selected_memory_ids"])
        claims = _selection_claims(method)
        if 2 <= len(selected) <= 4 and claims:
            eligible.append(
                {
                    "task_id": task_id,
                    "question_type": str(evaluation[task_id]["question_type"]),
                    "selected_memory_ids": list(selected),
                    "selection_relation_claims": list(claims),
                }
            )
    by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for value in eligible:
        by_type[value["question_type"]].append(value)
    chosen_ids = {
        value["task_id"]
        for question_type in sorted(by_type)
        for value in by_type[question_type][:3]
    }
    if len(chosen_ids) < 12:
        for value in eligible:
            chosen_ids.add(value["task_id"])
            if len(chosen_ids) >= min(12, len(eligible)):
                break
    selected = [value for value in eligible if value["task_id"] in chosen_ids][:MAX_TASKS]
    manifest = {
        "manifest_version": 1,
        "dataset": "LongMemEval",
        "split": "development_relation_attribution",
        "status": "frozen_before_relation_review_and_intervention_results",
        "source_selection_commit": selection_commit,
        "source_selection_config_hash": next(iter(config_hashes)),
        "source_manifest": "manifests/longmemeval_dev_60.json",
        "selection": {
            "rule": (
                "In frozen dev60 order, keep tasks with 2-4 final memories and at least "
                "one selection-stage relation claim; take up to three per question type, "
                "then fill to 12 from remaining eligible tasks, capped at 18."
            ),
            "uses_task_correctness": False,
            "uses_reviewer_or_intervention_results": False,
            "question_type_offline_only": True,
        },
        "eligible_count": len(eligible),
        "count": len(selected),
        "ids": [value["task_id"] for value in selected],
        "tasks": selected,
    }
    if path.is_file():
        existing = json.loads(path.read_text(encoding="utf-8"))
        if existing != manifest:
            raise FileExistsError("frozen relation-attribution development manifest differs")
        return existing
    atomic_json(path, manifest)
    return manifest


def load_development_manifest(path: Path = MANIFEST_PATH) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if (
        value.get("dataset") != "LongMemEval"
        or value.get("split") != "development_relation_attribution"
        or value.get("status") != "frozen_before_relation_review_and_intervention_results"
        or value.get("count") != len(value.get("ids", ()))
        or value.get("count", 0) > MAX_TASKS
    ):
        raise ValueError("invalid relation-attribution development manifest")
    return value


def _reader_result(value: Mapping[str, Any]) -> ReaderResult:
    return ReaderResult(
        str(value["answer"]),
        tuple(value.get("cited_memory_ids", ())),
        str(value.get("rationale", "")),
        str(value.get("raw_response", "")),
    )


def _evidence_recall(
    bundles: Sequence[MemoryBundle],
    reference_sessions: Sequence[str],
    reference_turns: Sequence[str],
) -> float | None:
    predicted_sessions, predicted_turns = _selected_sources(bundles)
    reference = set(reference_turns or reference_sessions)
    if not reference:
        return None
    predicted = set(predicted_turns if reference_turns else predicted_sessions)
    return len(predicted & reference) / len(reference)


class RelationAttributionDevelopmentRunner:
    def __init__(
        self,
        *,
        commit: str,
        manifest: Mapping[str, Any],
        selection_rows: Sequence[Mapping[str, Any]],
        online_tasks: Mapping[str, OnlineTask],
        evaluation: Mapping[str, Mapping[str, Any]],
        model_factory,
        output_root: Path | None = None,
        report_path: Path = REPORT_PATH,
        live_report_path: Path = LIVE_REPORT_PATH,
    ):
        self.commit = commit
        self.manifest = dict(manifest)
        self.selection_rows = {str(row["task_id"]): row for row in selection_rows}
        self.online_tasks = dict(online_tasks)
        self.evaluation = evaluation
        self.model_factory = model_factory
        self.output_root = Path(output_root or output_root_for(commit))
        self.report_path = Path(report_path)
        self.live_report_path = Path(live_report_path)
        self.output_root.mkdir(parents=True, exist_ok=True)
        ids = set(self.manifest["ids"])
        if not ids.issubset(self.selection_rows) or not ids.issubset(self.online_tasks):
            raise ValueError("relation-attribution inputs do not cover the frozen manifest")
        source_commit = str(self.manifest["source_selection_commit"])
        if any(
            self.selection_rows[task_id].get("git_commit") != source_commit
            or self.selection_rows[task_id].get("status") != "complete"
            for task_id in ids
        ):
            raise ValueError("relation-attribution selection rows differ from frozen source")
        self.usage = UsageRecorder(self.output_root / "usage.jsonl")
        self.validator = ContextPreservingInterventionValidator(effect_threshold=0.02)
        self.config = {
            "protocol": PROTOCOL,
            "git_commit": commit,
            "source_selection_commit": source_commit,
            "manifest_hash": canonical_hash(self.manifest),
            "model_id": MODEL_ID,
            "temperature": TEMPERATURE,
            "reviewer_prompt_version": CONTEXTUAL_PROMPT_VERSION,
            "reader_prompt_version": CONTEXTUAL_READER_PROMPT_VERSION,
            "judge_prompt_version": JUDGE_PROMPT_VERSION,
            "effect_threshold": 0.02,
            "max_proposed_rules": 0,
            "scope": "member and relation attribution with context-preserving replay; no rule writeback",
        }
        self.config_hash = canonical_hash(self.config)
        atomic_json(self.output_root / "config.json", self.config)
        atomic_text(self.output_root / "git_commit.txt", commit)
        atomic_text(self.output_root / "protocol_version.txt", PROTOCOL)

    def _model(self, usage_task_id: str, role: str, prompt_version: str):
        tracked = RoleTrackedMarkdownModel(
            self.model_factory(usage_task_id, role),
            task_id=usage_task_id,
            role=role,
            usage_recorder=self.usage,
            evidence_target="LongMemEval relation attribution development",
        )
        return CachedMarkdownModel(
            tracked,
            self.output_root / "raw_trace.jsonl",
            model_id=MODEL_ID,
            prompt_version=prompt_version,
        )

    def _reader(self, usage_task_id: str) -> ContentCachedReader:
        return ContentCachedReader(
            self._model(usage_task_id, "intervention_reader", CONTEXTUAL_READER_PROMPT_VERSION),
            self.output_root / "cache" / "reader_results.jsonl",
            model_id=MODEL_ID,
            temperature=TEMPERATURE,
            max_retries=2,
            prompt_version=CONTEXTUAL_READER_PROMPT_VERSION,
            locale="en-US",
        )

    def _judge(self, usage_task_id: str) -> JudgeRunner:
        return JudgeRunner(
            self.model_factory(usage_task_id, "intervention_judge"),
            self.output_root / "cache" / "judge_results.jsonl",
            usage_recorder=self.usage,
            temperature=TEMPERATURE,
            max_parse_retries=2,
            judge_id="fixed-markdown-judge",
            model_id=MODEL_ID,
            usage_role="intervention_judge",
            evidence_target="LongMemEval context-preserving intervention evaluation",
        )

    def _review(
        self,
        task: OnlineTask,
        context,
        selected: Sequence[MemoryBundle],
        method: Mapping[str, Any],
        claims: Sequence[RelationClaim],
    ):
        cached = ContentCachedSetContributionReviewer(
            self._model(task.task_id, "set_reviewer", CONTEXTUAL_PROMPT_VERSION),
            self.output_root / "cache" / "reviewer_results.jsonl",
            model_id=MODEL_ID,
            temperature=TEMPERATURE,
            max_parse_retries=2,
        ).review(
            task,
            context,
            selected,
            _reader_result(method["reader"]),
            result_correct=bool(method["judge"]["correct"]),
            relation_claims=claims,
            max_proposed_rules=0,
        )
        return cached

    def _variant(
        self,
        *,
        task: OnlineTask,
        context,
        plan_id: str,
        variant_name: str,
        bundles: Sequence[MemoryBundle],
        reference_answer: str,
        reference_sessions: Sequence[str],
        reference_turns: Sequence[str],
    ) -> dict[str, Any]:
        key = f"{task.task_id}:{plan_id}:{variant_name}"
        existing = {
            (str(row["plan_id"]), str(row["variant"])): row
            for row in jsonl_rows(self.output_root / "intervention_results.jsonl")
        }
        if (plan_id, variant_name) in existing:
            return existing[(plan_id, variant_name)]
        brief = build_task_brief(task)
        reader = self._reader(key).answer(brief, bundles, context=context)
        judged = self._judge(key).evaluate_offline(
            task_id=key,
            question=task.question,
            reference_answer=reference_answer,
            predicted_answer=reader.result.answer,
            language=context.language,
        )
        metrics = {
            "judge": float(judged.correct),
            "f1": answer_f1(reader.result.answer, reference_answer),
            "evidence_hit": _evidence_recall(
                bundles, reference_sessions, reference_turns
            ),
        }
        row = {
            "task_id": task.task_id,
            "plan_id": plan_id,
            "variant": variant_name,
            "active_memory_ids": [bundle.memory_id for bundle in bundles],
            "reader": {**asdict(reader.result), "cache_key": reader.cache_key, "cached": reader.cached},
            "judge": asdict(judged),
            "metrics": metrics,
        }
        append_jsonl(self.output_root / "intervention_results.jsonl", row)
        return row

    def _run_task(self, task_id: str) -> dict[str, Any]:
        started = perf_counter()
        source = self.selection_rows[task_id]
        task = self.online_tasks[task_id]
        context = ContextBuilder(LongMemEvalContextAdapter()).build(task)
        if context.context_hash() != source["context_hash"]:
            raise ValueError("rebuilt ContextState differs from the selection source")
        pool = CandidatePool.from_dict(source["candidate_pool"])
        method = source["methods"]["contextual_verified"]
        by_id = {bundle.memory_id: bundle for bundle in pool.candidates}
        selected_ids = tuple(str(value) for value in method["selected_memory_ids"])
        selected = tuple(by_id[value] for value in selected_ids)
        claims = _relation_claim_objects(method)
        cached_review = self._review(task, context, selected, method, claims)
        review: SetContributionReview = cached_review.review
        plans = self.validator.build_plans(task_id, pool, selected_ids, review)
        label = self.evaluation[task_id]
        reference_answer = str(label["answer"])
        reference_sessions, reference_turns = _reference_sources(task, label)
        baseline_metrics = {
            "judge": float(bool(method["judge"]["correct"])),
            "f1": float(method["metrics"]["answer_f1"]),
            "evidence_hit": _evidence_recall(
                selected, reference_sessions, reference_turns
            ),
        }
        intervention_rows = []
        evidence = []
        for plan in plans:
            variants = {}
            reader_keys = []
            judge_keys = []
            for variant in plan.variants:
                bundles = tuple(by_id[value] for value in variant.active_memory_ids)
                row = self._variant(
                    task=task,
                    context=context,
                    plan_id=plan.plan_id,
                    variant_name=variant.name,
                    bundles=bundles,
                    reference_answer=reference_answer,
                    reference_sessions=reference_sessions,
                    reference_turns=reference_turns,
                )
                intervention_rows.append(row)
                variants[variant.name] = row["metrics"]
                reader_keys.append(str(row["reader"]["cache_key"]))
                judge_keys.append(str(row["judge"]["cache_key"]))
            evidence.append(
                self.validator.assess(
                    plan,
                    task_id=task_id,
                    context=context,
                    baseline_metrics=baseline_metrics,
                    variant_metrics=variants,
                    reader_cache_keys=reader_keys,
                    judge_cache_keys=judge_keys,
                )
            )
        task_root = self.output_root / "tasks" / task_id
        review_contract = SetContributionReviewer.render_contextual_contract(
            task,
            context,
            selected,
            _reader_result(method["reader"]),
            result_correct=bool(method["judge"]["correct"]),
            relation_claims=claims,
            max_proposed_rules=0,
        )
        atomic_text(
            task_root / "reviewer_prompt.md",
            review_contract.system_prompt + "\n\n" + review_contract.user_prompt,
        )
        atomic_text(task_root / "reviewer_response.md", review.raw_markdown)
        atomic_json(task_root / "relation_review.json", review.canonical_dict())
        atomic_json(task_root / "intervention_plans.json", [plan.to_dict() for plan in plans])
        atomic_json(task_root / "status.json", {"status": "complete", "task_id": task_id})
        return {
            "status": "complete",
            "protocol": PROTOCOL,
            "git_commit": self.commit,
            "config_hash": self.config_hash,
            "task_id": task_id,
            "source_selection_commit": self.manifest["source_selection_commit"],
            "context_hash": context.context_hash(),
            "selected_memory_ids": list(selected_ids),
            "selection_relation_claims": [asdict(value) for value in claims],
            "relation_review": review.canonical_dict(),
            "review_cache_key": cached_review.cache_key,
            "review_cached": cached_review.cached,
            "plans": [plan.to_dict() for plan in plans],
            "validation_evidence": [value.canonical_dict() for value in evidence],
            "elapsed_seconds": perf_counter() - started,
        }

    def _write_aggregates(self, rows: Sequence[Mapping[str, Any]]) -> None:
        atomic_json(
            self.output_root / "relation_review.json",
            {str(row["task_id"]): row["relation_review"] for row in rows},
        )
        atomic_json(
            self.output_root / "intervention_plans.json",
            [
                {"task_id": row["task_id"], **plan}
                for row in rows
                for plan in row["plans"]
            ],
        )
        evidence = [
            value for row in rows for value in row["validation_evidence"]
        ]
        summary = _summary(rows, evidence, self.usage.records())
        atomic_json(self.output_root / "relation_validation_summary.json", summary)
        _write_report(rows, summary, self.report_path)
        _write_report(rows, summary, self.live_report_path)

    def run(self) -> int:
        if git_commit(require_clean=True) != self.commit:
            raise RuntimeError("current commit differs from relation-attribution run")
        path = self.output_root / "results.jsonl"
        complete = {str(row["task_id"]): row for row in jsonl_rows(path)}
        failures = 0
        started = perf_counter()
        for task_id in self.manifest["ids"]:
            if task_id in complete:
                continue
            try:
                row = self._run_task(str(task_id))
                recorded_evidence = {
                    str(value["validation_id"])
                    for value in jsonl_rows(
                        self.output_root / "validation_evidence.jsonl"
                    )
                }
                for value in row["validation_evidence"]:
                    if str(value["validation_id"]) not in recorded_evidence:
                        append_jsonl(
                            self.output_root / "validation_evidence.jsonl", value
                        )
                        recorded_evidence.add(str(value["validation_id"]))
                append_jsonl(path, row)
                complete[str(task_id)] = row
                self._write_aggregates(tuple(complete.values()))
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
                    "completed": len(complete),
                    "expected": self.manifest["count"],
                    "failed": failures,
                    "elapsed_seconds": perf_counter() - started,
                },
            )
        self._write_aggregates(tuple(complete.values()))
        done = len(complete) == self.manifest["count"] and failures == 0
        atomic_json(
            self.output_root / "progress.json",
            {
                "status": "complete" if done else "incomplete",
                "completed": len(complete),
                "expected": self.manifest["count"],
                "failed": failures,
                "elapsed_seconds": perf_counter() - started,
            },
        )
        return 0 if done else 1


def _summary(rows, evidence, usage) -> dict[str, Any]:
    relation_counts = Counter(
        relation["relation_type"]
        for row in rows
        for relation in row["relation_review"]["relation_attributions"]
    )
    verdicts = Counter(value["verdict"] for value in evidence)
    member = [value for value in evidence if len(value["participant_memory_ids"]) == 1]
    relation = [value for value in evidence if len(value["participant_memory_ids"]) >= 2]
    plan_types = {
        plan["plan_id"]: plan.get("relation_type") or "member"
        for row in rows
        for plan in row["plans"]
    }
    usage_by_type: dict[str, list[Any]] = defaultdict(list)
    for record in usage:
        relation_type = next(
            (value for plan_id, value in plan_types.items() if plan_id in record.task_id),
            "reviewer",
        )
        usage_by_type[relation_type].append(record)
    plan_counts = Counter(plan_types.values())
    plan_counts["reviewer"] = len(rows)
    return {
        "task_count": len(rows),
        "selection_relation_counts": dict(
            Counter(
                claim["relation_type"]
                for row in rows
                for claim in row["selection_relation_claims"]
            )
        ),
        "review_relation_counts": dict(relation_counts),
        "evidence_count": len(evidence),
        "decidable_count": sum(value["verdict"] != "inconclusive" for value in evidence),
        "coverage_rate": (
            0.0 if not evidence else sum(value["verdict"] != "inconclusive" for value in evidence) / len(evidence)
        ),
        "verdict_counts": dict(verdicts),
        "member_support_rate": (
            None
            if not [value for value in member if value["verdict"] != "inconclusive"]
            else mean(
                value["verdict"] == "supported"
                for value in member
                if value["verdict"] != "inconclusive"
            )
        ),
        "relation_support_rate": (
            None
            if not [value for value in relation if value["verdict"] != "inconclusive"]
            else mean(
                value["verdict"] == "supported"
                for value in relation
                if value["verdict"] != "inconclusive"
            )
        ),
        "usage_by_relation_type": {
            relation_type: {
                "plan_count": plan_counts[relation_type],
                "requests": sum(record.request_count for record in values),
                "prompt_tokens": sum(record.prompt_tokens or 0 for record in values),
                "completion_tokens": sum(record.completion_tokens or 0 for record in values),
                "latency_seconds": sum(record.latency_seconds for record in values),
                "cost_cny": (
                    None
                    if any(record.cost_cny is None for record in values)
                    else sum(record.cost_cny or 0.0 for record in values)
                ),
                "requests_per_plan": (
                    sum(record.request_count for record in values)
                    / max(plan_counts[relation_type], 1)
                ),
                "tokens_per_plan": (
                    sum((record.prompt_tokens or 0) + (record.completion_tokens or 0) for record in values)
                    / max(plan_counts[relation_type], 1)
                ),
            }
            for relation_type, values in sorted(usage_by_type.items())
        },
    }


def _write_report(rows, summary, path: Path) -> None:
    lines = [
        "# LongMemEval 成员—关系归因开发实验",
        "",
        f"- 完成任务：{summary['task_count']}。",
        f"- 选择阶段关系：{summary['selection_relation_counts']}。",
        f"- 任务后关系：{summary['review_relation_counts']}。",
        f"- 可验证覆盖：{summary['decidable_count']}/{summary['evidence_count']} ({summary['coverage_rate']:.2%})。",
        f"- Verdict：{summary['verdict_counts']}。",
        f"- 成员归因可判定支持率：{summary['member_support_rate'] if summary['member_support_rate'] is not None else '—'}。",
        f"- 关系归因可判定支持率：{summary['relation_support_rate'] if summary['relation_support_rate'] is not None else '—'}。",
        "",
        "## 按关系类型调用与成本",
        "",
        "| 类型 | Plans | 请求 | 调用/Plan | tokens/Plan | Prompt tokens | Completion tokens | 延迟(s) | 费用 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for relation_type, value in summary["usage_by_relation_type"].items():
        cost_text = (
            "未提供"
            if value["cost_cny"] is None
            else f"¥{value['cost_cny']:.4f}"
        )
        lines.append(
            f"| {relation_type} | {value['plan_count']} | {value['requests']} | "
            f"{value['requests_per_plan']:.2f} | {value['tokens_per_plan']:.2f} | "
            f"{value['prompt_tokens']} | {value['completion_tokens']} | "
            f"{value['latency_seconds']:.2f} | "
            f"{cost_text} |"
        )
    lines.extend(("", "## 典型案例", ""))
    for row in rows[:5]:
        lines.append(
            f"- `{row['task_id']}`：选择关系 {len(row['selection_relation_claims'])} 条，"
            f"任务后关系 {len(row['relation_review']['relation_attributions'])} 条，"
            f"重放证据 {len(row['validation_evidence'])} 条。"
        )
    atomic_text(path, "\n".join(lines))


def run_cli(*, source_selection_commit: str, freeze_manifest: bool = False) -> int:
    development, _, _ = load_manifest("development")
    selection_root = longmemeval_formal_output_root(source_selection_commit, "dev60")
    selection_rows = jsonl_rows(selection_root / "results.jsonl")
    input_root = scientific_input_root(development, "development")
    _ensure_development_inputs(development)
    evaluation = json.loads((input_root / "evaluation.json").read_text(encoding="utf-8"))
    if freeze_manifest:
        freeze_development_manifest(
            selection_commit=source_selection_commit,
            selection_rows=selection_rows,
            development_manifest=development,
            evaluation=evaluation,
        )
        return 0
    commit = git_commit(require_clean=True)
    manifest = load_development_manifest()
    if manifest["source_selection_commit"] != source_selection_commit:
        raise ValueError("requested selection commit differs from frozen manifest")
    online_values = json.loads((input_root / "online.json").read_text(encoding="utf-8"))
    online = {str(value["task_id"]): to_online_task(value) for value in online_values}
    return RelationAttributionDevelopmentRunner(
        commit=commit,
        manifest=manifest,
        selection_rows=selection_rows,
        online_tasks=online,
        evaluation=evaluation,
        model_factory=_real_model_factory(),
    ).run()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-selection-commit", required=True)
    parser.add_argument("--freeze-manifest", action="store_true")
    args = parser.parse_args()
    raise SystemExit(
        run_cli(
            source_selection_commit=args.source_selection_commit,
            freeze_manifest=args.freeze_manifest,
        )
    )


if __name__ == "__main__":
    main()
