from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from time import perf_counter
from typing import Any, Mapping, Sequence

from adapters.context.longmemeval import LongMemEvalContextAdapter
from experience_control.audit import RelationInterventionValidator
from experience_control.context import ContextBuilder
from experience_control.core.models import CandidatePool, MemoryBundle, OnlineTask, ReaderResult
from experience_control.core.usage_rules import (
    RelationClaim,
    RuleCondition,
    SetContributionReview,
)
from experience_control.evaluation import (
    JudgeRunner,
    RoleTrackedMarkdownModel,
    UsageRecorder,
    answer_f1,
)
from experience_control.feedback import (
    ContentCachedSetContributionReviewer,
    RuleUpdatePolicy,
)
from experience_control.reader import ContentCachedReader
from experience_control.reporting.relation_attribution import (
    write_relation_attribution_report,
)
from experience_control.rules import RuleConsolidator, UsageRuleStore
from experience_control.storage import CachedMarkdownModel
from experiments.run_longmemeval_contextual_set import (
    ContextualLongMemEvalConfig,
    PROTOCOL as SELECTION_PROTOCOL,
    build_contextual_task,
)
from experiments.run_longmemeval_nested import ExplicitModel, _configure_siliconflow
from experiments.scientific_common import (
    MODEL_ID,
    ROOT,
    TEMPERATURE,
    append_jsonl,
    assert_online_only,
    canonical_hash,
    git_commit,
    jsonl_rows,
    scientific_input_root,
    scientific_output_root,
    to_online_task,
)


PROTOCOL = "longmemeval-contextual-attribution-v1"
AUDIT_MANIFEST = ROOT / "manifests" / "longmemeval_set_contribution_120.json"
REPORT_PATH = ROOT / "reports" / "LongMemEval_成员关系归因与消融.md"


@dataclass(frozen=True)
class AttributionConfig:
    model_id: str = MODEL_ID
    temperature: float = TEMPERATURE
    max_parse_retries: int = 2
    effect_threshold: float = 0.01
    max_addition_candidates: int = 1
    reviewer_prompt_version: str = "contextual-set-contribution-reviewer-v1"
    reader_prompt_version: str = "contextual-fixed-reader-v1"
    judge_prompt_version: str = "judge-markdown-v1"

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def load_audit_manifest(path: Path = AUDIT_MANIFEST) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if (
        value.get("dataset") != "LongMemEval"
        or value.get("split") != "main_test_contribution_validation"
        or value.get("status") != "frozen_before_intervention_results"
        or value.get("count") != 120
        or len(value.get("ids", ())) != 120
    ):
        raise ValueError("invalid frozen 120-task attribution manifest")
    return value


def _reader_result(value: Mapping[str, Any]) -> ReaderResult:
    return ReaderResult(
        str(value["answer"]),
        tuple(value.get("cited_memory_ids", ())),
        str(value.get("rationale", "")),
        str(value.get("raw_response", "")),
    )


def _relation_claims(trace: Mapping[str, Any]) -> tuple[RelationClaim, ...]:
    source = trace.get("relation_claims", ())
    return tuple(
        RelationClaim(
            participant_memory_ids=tuple(item["participant_memory_ids"]),
            relation_type=item["relation_type"],
            context_conditions=tuple(
                RuleCondition.from_dict(condition)
                for condition in item.get("context_conditions", ())
            ),
            confidence=float(item["confidence"]),
            rationale=str(item["rationale"]),
        )
        for item in source
    )


class RelationAttributionRunner:
    def __init__(
        self,
        *,
        commit: str,
        audit_manifest: Mapping[str, Any],
        formal_rows: Sequence[Mapping[str, Any]],
        online_tasks: Mapping[str, OnlineTask],
        evaluation: Mapping[str, Mapping[str, Any]],
        output_root: Path,
        model_factory,
        config: AttributionConfig | None = None,
    ):
        self.commit = commit
        self.audit_manifest = dict(audit_manifest)
        self.formal_rows = {str(row["task_id"]): dict(row) for row in formal_rows}
        self.online_tasks = dict(online_tasks)
        self.evaluation = dict(evaluation)
        self.output_root = Path(output_root)
        self.model_factory = model_factory
        self.config = config or AttributionConfig()
        ids = tuple(self.audit_manifest["ids"])
        if not set(ids).issubset(self.formal_rows) or not set(ids).issubset(self.online_tasks):
            raise ValueError("formal rows and online tasks must cover the frozen audit manifest")
        if any(
            self.formal_rows[task_id].get("protocol") != SELECTION_PROTOCOL
            or self.formal_rows[task_id].get("git_commit") != commit
            or self.formal_rows[task_id].get("status") != "complete"
            for task_id in ids
        ):
            raise ValueError("attribution requires complete contextual selection results from one commit")
        self.usage = UsageRecorder(self.output_root / "usage.jsonl")
        self.validator = RelationInterventionValidator(
            effect_threshold=self.config.effect_threshold
        )
        self.rule_store = UsageRuleStore(self.output_root / "usage_rules")
        self.config_payload = {
            "protocol": PROTOCOL,
            "git_commit": commit,
            "audit_manifest_hash": canonical_hash(self.audit_manifest),
            "config": self.config.to_dict(),
            "formal_selection_protocol": SELECTION_PROTOCOL,
        }
        self.config_hash = canonical_hash(self.config_payload)

    def _model(self, task_id: str, role: str, prompt_version: str):
        tracked = RoleTrackedMarkdownModel(
            self.model_factory(task_id, role),
            task_id=task_id,
            role=role,
            usage_recorder=self.usage,
        )
        return CachedMarkdownModel(
            tracked,
            self.output_root / "raw_trace.jsonl",
            model_id=self.config.model_id,
            prompt_version=prompt_version,
        )

    def _reader(self, task_id: str) -> ContentCachedReader:
        return ContentCachedReader(
            self._model(task_id, "intervention_reader", self.config.reader_prompt_version),
            self.output_root / "cache" / "reader_results.jsonl",
            model_id=self.config.model_id,
            temperature=self.config.temperature,
            max_retries=self.config.max_parse_retries,
            prompt_version=self.config.reader_prompt_version,
        )

    def _judge(self, task_id: str) -> JudgeRunner:
        return JudgeRunner(
            self.model_factory(task_id, "intervention_judge"),
            self.output_root / "cache" / "judge_results.jsonl",
            usage_recorder=self.usage,
            temperature=self.config.temperature,
            max_parse_retries=self.config.max_parse_retries,
            judge_id="fixed-markdown-judge",
            model_id=self.config.model_id,
        )

    def _review(
        self,
        task: OnlineTask,
        context,
        bundles: Sequence[MemoryBundle],
        reader_result: ReaderResult,
        correct: bool,
        relation_claims: Sequence[RelationClaim],
    ):
        if not bundles:
            return SetContributionReview((), (), (), ""), None
        cached = ContentCachedSetContributionReviewer(
            self._model(task.task_id, "set_reviewer", self.config.reviewer_prompt_version),
            self.output_root / "cache" / "reviewer_results.jsonl",
            model_id=self.config.model_id,
            temperature=self.config.temperature,
            max_parse_retries=self.config.max_parse_retries,
        ).review(
            task,
            context,
            bundles,
            reader_result,
            result_correct=correct,
            relation_claims=relation_claims,
        )
        return cached.review, {
            "cache_key": cached.cache_key,
            "cached": cached.cached,
        }

    def _run_task(self, task_id: str) -> dict[str, Any]:
        started = perf_counter()
        formal = self.formal_rows[task_id]
        task = self.online_tasks[task_id]
        context = ContextBuilder(LongMemEvalContextAdapter()).build(task)
        pool = CandidatePool.from_dict(formal["candidate_pool"])
        method = formal["methods"]["contextual_verified"]
        selected_ids = tuple(method["selected_memory_ids"])
        by_id = {bundle.memory_id: bundle for bundle in pool.candidates}
        selected = tuple(by_id[memory_id] for memory_id in selected_ids)
        claims = _relation_claims(
            method["selection_trace"].get(
                "base_contextual_selection", method["selection_trace"]
            )
        )
        reader_result = _reader_result(method["reader"])
        review, review_cache = self._review(
            task,
            context,
            selected,
            reader_result,
            bool(method["judge"]["correct"]),
            claims,
        )
        addition = tuple(
            bundle.memory_id
            for bundle in pool.candidates
            if bundle.memory_id not in selected_ids
        )[: self.config.max_addition_candidates]
        plans = self.validator.build_plans(
            task_id, pool, selected_ids, review, addition_memory_ids=addition
        )
        label = self.evaluation[task_id]
        brief = build_contextual_task(task, ContextualLongMemEvalConfig())
        baseline_metrics = {
            "judge": float(bool(method["judge"]["correct"])),
            "f1": float(method["metrics"]["answer_f1"]),
        }
        interventions = []
        evidence = []
        for plan in plans:
            variant_metrics = {}
            reader_keys = []
            judge_keys = []
            for variant in plan.variants:
                bundles = tuple(by_id[memory_id] for memory_id in variant.active_memory_ids)
                reader = self._reader(task_id).answer(brief, bundles, context=context)
                judged = self._judge(task_id).evaluate_offline(
                    task_id=f"{task_id}:{plan.plan_id}:{variant.name}",
                    question=task.question,
                    reference_answer=str(label["answer"]),
                    predicted_answer=reader.result.answer,
                    language=context.language,
                )
                metrics = {
                    "judge": float(judged.correct),
                    "f1": answer_f1(reader.result.answer, str(label["answer"])),
                }
                variant_metrics[variant.name] = metrics
                reader_keys.append(reader.cache_key)
                judge_keys.append(judged.cache_key)
                interventions.append(
                    {
                        "plan_id": plan.plan_id,
                        "variant": variant.name,
                        "active_memory_ids": list(variant.active_memory_ids),
                        "reader": {**asdict(reader.result), "cache_key": reader.cache_key, "cached": reader.cached},
                        "judge": asdict(judged),
                        "metrics": metrics,
                    }
                )
            evidence.append(
                self.validator.assess(
                    plan,
                    task_id=task_id,
                    context=context,
                    baseline_metrics=baseline_metrics,
                    variant_metrics=variant_metrics,
                    reader_cache_keys=reader_keys,
                    judge_cache_keys=judge_keys,
                )
            )
        update = RuleUpdatePolicy(RuleConsolidator(self.rule_store)).update(
            review,
            task_id=task_id,
            selected_memory_ids=selected_ids,
            locale=context.language,
            forbidden_texts=(
                task.question,
                str(label["answer"]),
                reader_result.answer,
            ),
            evidence=evidence,
        ) if review.proposed_rules else None
        return {
            "status": "complete",
            "protocol": PROTOCOL,
            "task_id": task_id,
            "git_commit": self.commit,
            "config_hash": self.config_hash,
            "context_hash": context.context_hash(),
            "formal_result_hash": canonical_hash(method),
            "review": review.canonical_dict(),
            "review_cache": review_cache,
            "plans": [plan.to_dict() for plan in plans],
            "interventions": interventions,
            "validation_evidence": [item.canonical_dict() for item in evidence],
            "rule_update": (
                {
                    "written_rules": [rule.canonical_dict() for rule in update.written_rules],
                    "retired_rule_ids": list(update.retired_rule_ids),
                    "skipped_rule_ids": list(update.skipped_rule_ids),
                    "validation_ids": list(update.validation_ids),
                }
                if update else {
                    "written_rules": [], "retired_rule_ids": [],
                    "skipped_rule_ids": [], "validation_ids": []
                }
            ),
            "elapsed_seconds": perf_counter() - started,
        }

    def run(self, *, limit: int | None = None) -> int:
        path = self.output_root / "results.jsonl"
        existing = {str(row["task_id"]): row for row in jsonl_rows(path)}
        if any(row.get("config_hash") != self.config_hash for row in existing.values()):
            raise ValueError("attribution results mix configurations")
        pending = [task_id for task_id in self.audit_manifest["ids"] if task_id not in existing]
        if limit is not None:
            pending = pending[:limit]
        completed = 0
        failures = []
        for task_id in pending:
            try:
                append_jsonl(path, self._run_task(task_id))
                completed += 1
                write_relation_attribution_report(
                    output_root=self.output_root,
                    report_path=REPORT_PATH,
                )
                write_relation_attribution_report(
                    output_root=self.output_root,
                    report_path=ROOT / "reports" / "live" / "成员关系归因进度.md",
                )
            except Exception as error:
                failure = {
                    "task_id": task_id,
                    "git_commit": self.commit,
                    "config_hash": self.config_hash,
                    "error_type": type(error).__name__,
                    "error": str(error),
                }
                append_jsonl(self.output_root / "failures.jsonl", failure)
                failures.append(failure)
        if failures:
            raise RuntimeError("relation attribution has isolated failures")
        return completed


def _real_model_factory():
    _configure_siliconflow()
    from llm.controller import LLM

    def factory(task_id: str, role: str):
        return ExplicitModel(LLM(), MODEL_ID)

    return factory


def run_cli(*, limit: int | None = None, allow_attribution: bool = False) -> int:
    if not allow_attribution:
        raise RuntimeError("relation attribution requires --allow-attribution")
    commit = git_commit(require_clean=True)
    audit = load_audit_manifest()
    main_root = scientific_output_root(commit, "test440")
    formal_rows = jsonl_rows(main_root / "results.jsonl")
    if len(formal_rows) != 440:
        raise RuntimeError("attribution starts only after one complete 440-task run")
    manifest = json.loads((ROOT / "manifests" / "longmemeval_test_440.json").read_text(encoding="utf-8"))
    input_root = scientific_input_root(manifest, "main_test")
    online_values = json.loads((input_root / "online.json").read_text(encoding="utf-8"))
    assert_online_only(online_values)
    online = {value["task_id"]: to_online_task(value) for value in online_values}
    evaluation = json.loads((input_root / "evaluation.json").read_text(encoding="utf-8"))
    runner = RelationAttributionRunner(
        commit=commit,
        audit_manifest=audit,
        formal_rows=formal_rows,
        online_tasks=online,
        evaluation=evaluation,
        output_root=main_root / "relation_attribution",
        model_factory=_real_model_factory(),
    )
    return runner.run(limit=limit)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int)
    parser.add_argument("--allow-attribution", action="store_true")
    args = parser.parse_args()
    run_cli(limit=args.limit, allow_attribution=args.allow_attribution)


if __name__ == "__main__":
    main()
