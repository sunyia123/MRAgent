from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from time import perf_counter
from typing import Any, Callable, Mapping, Sequence

from adapters.context.longmemeval import LongMemEvalContextAdapter
from experience_control.audit import ContextPreservingInterventionValidator
from experience_control.context import ContextBuilder
from experience_control.context.renderer import render_context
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
    CONTEXTUAL_PROMPT_VERSION,
    ContentCachedSetContributionReviewer,
    ReviewFeatures,
    RuleUpdatePolicy,
    SetContributionReviewer,
)
from experience_control.pipeline import ContextualSelectionPipeline
from experience_control.prompts.concepts import CONCEPT_CONTRACT_VERSION
from experience_control.prompts.contracts import PROMPT_CONTRACT_VERSION
from experience_control.reader import (
    CONTEXTUAL_READER_PROMPT_VERSION,
    ContentCachedReader,
    FixedReader,
)
from experience_control.reporting.relation_attribution import (
    write_relation_attribution_report,
)
from experience_control.reporting.change_log import record_change
from experience_control.reporting.task_artifacts import (
    atomic_json,
    safe_task_name,
    write_task_artifacts,
)
from experience_control.rules import RuleConsolidator, UsageRuleStore
from experience_control.rules.matcher import MATCHER_VERSION
from experience_control.selection.contextual_set_selector import (
    PROMPT_VERSION as SELECTOR_PROMPT_VERSION,
    ContextualSetSelectionRun,
    ContextualSetSelector,
)
from experience_control.selection.contextual_set_verifier import (
    PROMPT_VERSION as VERIFIER_PROMPT_VERSION,
    ContextualSetVerifier,
)
from experience_control.selection.token_counter import TOKEN_COUNTER_VERSION
from experience_control.selection.common import MarkdownParseFailure
from experience_control.selection.set_parser import parse_set_selection
from experience_control.storage import CachedMarkdownModel
from experiments.run_longmemeval_contextual_set import (
    ContextualLongMemEvalConfig,
    PROTOCOL as SELECTION_PROTOCOL,
    _bundle_tokens,
    _contract_trace,
    build_contextual_task,
)
from experiments.report_contextual_results import write_live_api_cost_report
from experiments.ablation_registry import BY_ID, MECHANISM_ABLATIONS
from experiments.run_longmemeval_nested import (
    RoutedExplicitModel,
    _configure_siliconflow,
)
from experiments.scientific_common import (
    MODEL_ID,
    ROOT,
    TEMPERATURE,
    append_jsonl,
    assert_online_only,
    canonical_hash,
    git_commit,
    jsonl_rows,
    longmemeval_formal_output_root,
    relation_attribution_output_root,
    scientific_input_root,
    to_online_task,
)


PROTOCOL = "longmemeval-contextual-attribution-v1"
CALL_EVIDENCE = {
    "set_reviewer": "集合成员与关系归因消融",
    "mechanism_selector": "任务环境、时间、关系与最小集机制消融",
    "mechanism_reader": "机制消融任务执行结果",
    "mechanism_judge": "机制消融语义正确性评价",
    "intervention_reader": "删除、添加、替代与组合受控重放",
    "intervention_judge": "受控重放结果依赖判定",
}


def _call_evidence(role: str) -> str | None:
    if role.startswith("mechanism_") and role.endswith("_selector"):
        return CALL_EVIDENCE["mechanism_selector"]
    return CALL_EVIDENCE.get(role)


AUDIT_MANIFEST = ROOT / "manifests" / "longmemeval_set_contribution_120.json"
REPORT_PATH = ROOT / "reports" / "LongMemEval_经验成员关系归因与受控重放_正式结果.md"

ATTRIBUTION_REVIEW_CONDITIONS = {
    "without_reader_trace": (
        "不提供 Reader 引用和依据",
        ReviewFeatures(include_reader_trace=False),
    ),
    "without_context_state": (
        "不提供任务—环境状态",
        ReviewFeatures(include_context_state=False),
    ),
    "without_relation_attribution": (
        "不要求关系归因",
        ReviewFeatures(include_relation_attribution=False),
    ),
}

_TOKEN_BUDGET_ERROR = "selected set exceeds the context-token budget"


def _fit_selected_ids_to_budget(
    selected_memory_ids: Sequence[str],
    candidates: Sequence[MemoryBundle],
    *,
    locale: str,
    max_selected_tokens: int,
) -> tuple[str, ...]:
    by_id = {bundle.memory_id: bundle for bundle in candidates}
    kept: list[str] = []
    used_tokens = 0
    for memory_id in selected_memory_ids:
        bundle_tokens = _bundle_tokens((by_id[memory_id],), locale)
        if used_tokens + bundle_tokens <= max_selected_tokens:
            kept.append(memory_id)
            used_tokens += bundle_tokens
    return tuple(kept)


def _select_mechanism_with_token_budget_projection(
    selector: ContextualSetSelector,
    task: OnlineTask,
    context,
    pool: CandidatePool,
    matched_rules,
    *,
    max_selected_memories: int,
    max_selected_tokens: int,
    max_relation_claims: int,
    require_minimal_set: bool,
) -> ContextualSetSelectionRun:
    try:
        return selector.select(
            task,
            context,
            pool,
            matched_rules,
            max_selected_memories=max_selected_memories,
            max_selected_tokens=max_selected_tokens,
            max_relation_claims=max_relation_claims,
            require_minimal_set=require_minimal_set,
        )
    except MarkdownParseFailure as error:
        if not error.parse_errors or any(
            parse_error != _TOKEN_BUDGET_ERROR
            for parse_error in error.parse_errors
        ):
            raise

        candidates = tuple(pool.candidates)
        parsed = parse_set_selection(
            error.raw_attempts[-1],
            locale=context.language,
            candidates=candidates,
            matched_rule_ids=tuple(
                match.rule.rule_id for match in matched_rules
            ),
            max_selected_memories=max_selected_memories,
            max_selected_tokens=10**9,
            max_relation_claims=max_relation_claims,
        )
        kept_ids = _fit_selected_ids_to_budget(
            parsed.selected_memory_ids,
            candidates,
            locale=context.language,
            max_selected_tokens=max_selected_tokens,
        )
        kept = set(kept_ids)
        projected = replace(
            parsed,
            selected_memory_ids=kept_ids,
            sufficiency="uncertain",
            relation_claims=tuple(
                claim
                for claim in parsed.relation_claims
                if set(claim.participant_memory_ids).issubset(kept)
            ),
            missing_information=tuple(parsed.missing_information)
            + (
                "One or more model-selected experiences were omitted to satisfy the fixed context-token budget.",
            ),
            recommend_verification=True,
            verification_reason=(
                parsed.verification_reason.rstrip(". ")
                + "; the selected set was deterministically projected into the fixed context-token budget."
            ),
            unique_contributions=tuple(
                item for item in parsed.unique_contributions if item[0] in kept
            ),
        )
        by_id = {bundle.memory_id: bundle for bundle in candidates}
        contract = selector.render_contract(
            task,
            context,
            pool,
            matched_rules,
            max_selected_memories=max_selected_memories,
            max_selected_tokens=max_selected_tokens,
            max_relation_claims=max_relation_claims,
            require_minimal_set=require_minimal_set,
        )
        return ContextualSetSelectionRun(
            result=projected,
            selected_bundles=tuple(by_id[memory_id] for memory_id in kept_ids),
            verification_reasons=("token_budget_projection",),
            raw_attempts=error.raw_attempts,
            contract=contract,
        )


def _messages_markdown(messages: Sequence[Mapping[str, str]]) -> str:
    return "\n\n".join(
        f"## {message['role'].title()}\n\n{message['content']}"
        for message in messages
    )


_FORMAL_REQUIRED_ARTIFACTS = {
    "matched_rules.json": "matched_rules.json",
    "methods/contextual_verified/selector_prompt.md": "selector_prompt.md",
    "methods/contextual_verified/selector_response.md": "selector_response.md",
    "methods/contextual_verified/selection_result.json": "selection_result.json",
    "methods/contextual_verified/final_set.json": "final_set.json",
    "methods/contextual_verified/reader_prompt.md": "reader_prompt.md",
    "methods/contextual_verified/reader_response.md": "reader_response.md",
    "methods/contextual_verified/reader_result.json": "reader_result.json",
    "methods/contextual_verified/judge_prompt.md": "judge_prompt.md",
    "methods/contextual_verified/judge_response.md": "judge_response.md",
    "methods/contextual_verified/judge_result.json": "judge_result.json",
}
_FORMAL_OPTIONAL_ARTIFACTS = {
    "methods/contextual_verified/verifier_prompt.md": "verifier_prompt.md",
    "methods/contextual_verified/verifier_response.md": "verifier_response.md",
}


def load_formal_task_artifacts(task_root: Path) -> dict[str, object]:
    artifacts: dict[str, object] = {}
    for source, target in _FORMAL_REQUIRED_ARTIFACTS.items():
        path = task_root / source
        if not path.is_file():
            raise FileNotFoundError(f"missing formal source artifact: {path}")
        artifacts[target] = (
            path.read_text(encoding="utf-8")
            if path.suffix == ".md"
            else json.loads(path.read_text(encoding="utf-8"))
        )
    optional = {
        target: task_root / source
        for source, target in _FORMAL_OPTIONAL_ARTIFACTS.items()
    }
    present = {target for target, path in optional.items() if path.is_file()}
    if present and present != set(optional):
        raise FileNotFoundError("formal verifier prompt and response must exist together")
    for target, path in optional.items():
        if path.is_file():
            artifacts[target] = path.read_text(encoding="utf-8")
    return artifacts


@dataclass(frozen=True)
class AttributionConfig:
    model_id: str = MODEL_ID
    temperature: float = TEMPERATURE
    max_parse_retries: int = 2
    effect_threshold: float = 0.01
    max_addition_candidates: int = 1
    reviewer_prompt_version: str = CONTEXTUAL_PROMPT_VERSION
    reader_prompt_version: str = CONTEXTUAL_READER_PROMPT_VERSION
    judge_prompt_version: str = "judge-markdown-v1"
    token_counter_version: str = TOKEN_COUNTER_VERSION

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


def _selected_relation_claims(
    claims: Sequence[RelationClaim],
    selected_memory_ids: Sequence[str],
) -> tuple[RelationClaim, ...]:
    selected = set(selected_memory_ids)
    return tuple(
        claim
        for claim in claims
        if set(claim.participant_memory_ids).issubset(selected)
    )


class RelationAttributionRunner:
    def __init__(
        self,
        *,
        commit: str,
        audit_manifest: Mapping[str, Any],
        formal_rows: Sequence[Mapping[str, Any]],
        online_tasks: Mapping[str, OnlineTask],
        evaluation_loader: Callable[[str], Mapping[str, Any]],
        output_root: Path,
        model_factory,
        config: AttributionConfig | None = None,
    ):
        self.commit = commit
        self.audit_manifest = dict(audit_manifest)
        self.formal_rows = {str(row["task_id"]): dict(row) for row in formal_rows}
        self.online_tasks = dict(online_tasks)
        self.evaluation_loader = evaluation_loader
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
        formal_config_hashes = {
            str(self.formal_rows[task_id]["config_hash"]) for task_id in ids
        }
        if len(formal_config_hashes) != 1:
            raise ValueError("attribution source rows must share one formal configuration")
        retrieval_policies = {
            str(self.formal_rows[task_id]["candidate_pool"]["retrieval_policy"])
            for task_id in ids
        }
        if len(retrieval_policies) != 1:
            raise ValueError("attribution source rows must share one retrieval policy")
        self.usage = UsageRecorder(self.output_root / "usage.jsonl")
        self.validator = ContextPreservingInterventionValidator(
            effect_threshold=self.config.effect_threshold
        )
        self.rule_store = UsageRuleStore(self.output_root / "usage_rules")
        self.config_payload = {
            "protocol": PROTOCOL,
            "git_commit": commit,
            "audit_manifest": "manifests/longmemeval_set_contribution_120.json",
            "audit_manifest_hash": canonical_hash(self.audit_manifest),
            "config": self.config.to_dict(),
            "formal_selection_protocol": SELECTION_PROTOCOL,
            "formal_selection_config_hash": next(iter(formal_config_hashes)),
            "mechanism_ablation_features": {
                condition.condition_id: condition.features.to_dict()
                for condition in MECHANISM_ABLATIONS
            },
            "attribution_review_features": {
                condition_id: asdict(features)
                for condition_id, (_, features) in ATTRIBUTION_REVIEW_CONDITIONS.items()
            },
            "concept_contract_version": CONCEPT_CONTRACT_VERSION,
            "prompt_contract_version": PROMPT_CONTRACT_VERSION,
            "prompt_versions": {
                "selector": SELECTOR_PROMPT_VERSION,
                "reviewer": self.config.reviewer_prompt_version,
                "reader": self.config.reader_prompt_version,
                "judge": self.config.judge_prompt_version,
            },
            "retrieval_policy": next(iter(retrieval_policies)),
            "rule_matcher_version": MATCHER_VERSION,
            "call_evidence": CALL_EVIDENCE,
        }
        self.config_hash = canonical_hash(self.config_payload)

    def _model(self, task_id: str, role: str, prompt_version: str):
        tracked = RoleTrackedMarkdownModel(
            self.model_factory(task_id, role),
            task_id=task_id,
            role=role,
            usage_recorder=self.usage,
            evidence_target=_call_evidence(role),
        )
        return CachedMarkdownModel(
            tracked,
            self.output_root / "raw_trace.jsonl",
            model_id=self.config.model_id,
            prompt_version=prompt_version,
        )

    def _reader(
        self, task_id: str, *, role: str = "intervention_reader"
    ) -> ContentCachedReader:
        return ContentCachedReader(
            self._model(task_id, role, self.config.reader_prompt_version),
            self.output_root / "cache" / "reader_results.jsonl",
            model_id=self.config.model_id,
            temperature=self.config.temperature,
            max_retries=self.config.max_parse_retries,
            prompt_version=self.config.reader_prompt_version,
        )

    def _judge(
        self, task_id: str, *, role: str = "intervention_judge"
    ) -> JudgeRunner:
        return JudgeRunner(
            self.model_factory(task_id, role),
            self.output_root / "cache" / "judge_results.jsonl",
            usage_recorder=self.usage,
            temperature=self.config.temperature,
            max_parse_retries=self.config.max_parse_retries,
            judge_id="fixed-markdown-judge",
            model_id=self.config.model_id,
            usage_role=role,
            evidence_target=_call_evidence(role),
        )

    def _review(
        self,
        task: OnlineTask,
        context,
        bundles: Sequence[MemoryBundle],
        reader_result: ReaderResult,
        correct: bool,
        relation_claims: Sequence[RelationClaim],
        features: ReviewFeatures | None = None,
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
            features=features,
        )
        return cached.review, {
            "cache_key": cached.cache_key,
            "cached": cached.cached,
        }

    def _run_review_ablations(
        self,
        task: OnlineTask,
        context,
        bundles: Sequence[MemoryBundle],
        reader_result: ReaderResult,
        correct: bool,
        relation_claims: Sequence[RelationClaim],
        full_review: SetContributionReview,
        full_cache: Mapping[str, Any] | None,
    ) -> dict[str, dict[str, Any]]:
        values = {
            "full_review": {
                "display_name": "完整集合复盘",
                "features": asdict(ReviewFeatures()),
                "review": full_review.canonical_dict(),
                "cache": full_cache,
                "execute_controlled_replay": True,
            },
            "full_without_replay": {
                "display_name": "完整复盘但不执行受控重放",
                "features": asdict(ReviewFeatures()),
                "review": full_review.canonical_dict(),
                "cache": {**(full_cache or {}), "cache_replay": True},
                "execute_controlled_replay": False,
            },
        }
        for condition_id, (display_name, features) in ATTRIBUTION_REVIEW_CONDITIONS.items():
            review, cache = self._review(
                task,
                context,
                bundles,
                reader_result,
                correct,
                relation_claims,
                features=features,
            )
            contract = SetContributionReviewer.render_contextual_contract(
                task,
                context,
                bundles,
                reader_result,
                result_correct=correct,
                relation_claims=relation_claims,
                features=features,
            )
            values[condition_id] = {
                "display_name": display_name,
                "features": asdict(features),
                "review": review.canonical_dict(),
                "cache": cache,
                "execute_controlled_replay": False,
                "reviewer_prompt": contract.system_prompt + "\n\n" + contract.user_prompt,
            }
        return values

    def _run_mechanism_ablations(
        self,
        task: OnlineTask,
        context,
        pool: CandidatePool,
        formal: Mapping[str, Any],
    ) -> tuple[dict[str, dict[str, Any]], Mapping[str, Any]]:
        brief = build_contextual_task(task, ContextualLongMemEvalConfig())
        results: dict[str, dict[str, Any]] = {}
        pending: dict[str, tuple[Any, Any, Any, Any]] = {}
        for condition in MECHANISM_ABLATIONS:
            condition_id = condition.condition_id
            if condition_id == "without_verifier":
                reused = dict(formal["methods"]["contextual_set"])
                results[condition_id] = {
                    **reused,
                    "condition_id": condition_id,
                    "display_name": condition.display_name,
                    "cache_replay": True,
                    "source_condition": "contextual_set",
                }
                continue
            selector = ContextualSetSelector(
                self._model(
                    task.task_id,
                    f"mechanism_{condition_id}_selector",
                    SELECTOR_PROMPT_VERSION,
                ),
                temperature=self.config.temperature,
                max_parse_retries=self.config.max_parse_retries,
            )
            pipeline = ContextualSelectionPipeline(
                selector,
                ContextualSetVerifier(
                    self._model(
                        task.task_id,
                        f"mechanism_{condition_id}_unused_verifier",
                        VERIFIER_PROMPT_VERSION,
                    )
                ),
                candidate_k=pool.candidate_k,
            )
            preparation = pipeline.prepare(
                context,
                pool,
                (),
                features=condition.features,
                ranked_candidates=pool.candidates,
                retrieval_trace={"source": "frozen_main_candidate_pool"},
            )
            selection = _select_mechanism_with_token_budget_projection(
                selector,
                task,
                preparation.context,
                preparation.candidate_pool,
                preparation.matched_rules,
                max_selected_memories=4,
                max_selected_tokens=2048,
                max_relation_claims=(
                    4 if condition.features.expose_relation_claims else 0
                ),
                require_minimal_set=condition.features.enforce_minimal_set,
            )
            reader = self._reader(task.task_id, role="mechanism_reader").answer(
                brief,
                selection.selected_bundles,
                context=preparation.context,
            )
            pending[condition_id] = (condition, preparation, selection, reader)

        # Evaluation data remains unavailable until every new Selector and Reader is done.
        label = dict(self.evaluation_loader(task.task_id))
        for condition_id, values in pending.items():
            condition, preparation, selection, reader = values
            judged = self._judge(task.task_id, role="mechanism_judge").evaluate_offline(
                task_id=f"{task.task_id}:{condition_id}",
                question=task.question,
                reference_answer=str(label["answer"]),
                predicted_answer=reader.result.answer,
                language=preparation.context.language,
            )
            results[condition_id] = {
                "condition_id": condition_id,
                "display_name": condition.display_name,
                "features": condition.features.to_dict(),
                "context_hash": preparation.context.context_hash(),
                "selected_memory_ids": list(selection.result.selected_memory_ids),
                "selected_token_count": _bundle_tokens(
                    selection.selected_bundles, preparation.context.language
                ),
                "selection_trace": {
                    **selection.to_dict(),
                    "prompt_contract": _contract_trace(selection),
                },
                "reader": {
                    **asdict(reader.result),
                    "cache_key": reader.cache_key,
                    "cached": reader.cached,
                },
                "judge": asdict(judged),
                "metrics": {
                    "answer_f1": answer_f1(
                        reader.result.answer, str(label["answer"])
                    )
                },
            }
        return results, label

    def _run_task(self, task_id: str) -> dict[str, Any]:
        started = perf_counter()
        usage_before = len(self.usage.records())
        source_task_root = (
            longmemeval_formal_output_root(self.commit, "test440")
            / "tasks"
            / safe_task_name(task_id)
        )
        load_formal_task_artifacts(source_task_root)
        formal = self.formal_rows[task_id]
        task = self.online_tasks[task_id]
        context = ContextBuilder(LongMemEvalContextAdapter()).build(task)
        pool = CandidatePool.from_dict(formal["candidate_pool"])
        method = formal["methods"]["contextual_verified"]
        selected_ids = tuple(method["selected_memory_ids"])
        by_id = {bundle.memory_id: bundle for bundle in pool.candidates}
        selected = tuple(by_id[memory_id] for memory_id in selected_ids)
        claims = _selected_relation_claims(
            _relation_claims(
                method["selection_trace"].get(
                    "base_contextual_selection", method["selection_trace"]
                )
            ),
            selected_ids,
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
        review_ablations = self._run_review_ablations(
            task,
            context,
            selected,
            reader_result,
            bool(method["judge"]["correct"]),
            claims,
            review,
            review_cache,
        )
        reviewer_prompt = None
        if selected:
            reviewer_contract = SetContributionReviewer.render_contextual_contract(
                task,
                context,
                selected,
                reader_result,
                result_correct=bool(method["judge"]["correct"]),
                relation_claims=claims,
            )
            reviewer_prompt = (
                reviewer_contract.system_prompt
                + "\n\n"
                + reviewer_contract.user_prompt
            )
        addition = tuple(
            bundle.memory_id
            for bundle in pool.candidates
            if bundle.memory_id not in selected_ids
        )[: self.config.max_addition_candidates]
        plans = self.validator.build_plans(
            task_id, pool, selected_ids, review, addition_memory_ids=addition
        )
        mechanism_ablations, label = self._run_mechanism_ablations(
            task, context, pool, formal
        )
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
                        "artifact_trace": {
                            "reader_prompt": _messages_markdown(
                                FixedReader.render_messages(
                                    brief,
                                    tuple(sorted(bundles, key=lambda item: item.memory_id)),
                                    context=context,
                                )
                            ),
                            "reader_response": reader.result.raw_response,
                            "judge_prompt": _messages_markdown(
                                JudgeRunner.render_messages(
                                    task.question,
                                    str(label["answer"]),
                                    reader.result.answer,
                                    context.language,
                                )
                            ),
                            "judge_response": judged.raw_response,
                        },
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
        usage_after = self.usage.records()
        return {
            "status": "complete",
            "protocol": PROTOCOL,
            "task_id": task_id,
            "git_commit": self.commit,
            "config_hash": self.config_hash,
            "config": self.config_payload,
            "context_hash": context.context_hash(),
            "context": context.canonical_dict(),
            "context_rendered": render_context(context),
            "candidate_pool": pool.to_dict(),
            "candidate_pool_hash": canonical_hash(pool.to_dict()),
            "selected_memory_ids": list(selected_ids),
            "formal_result_hash": canonical_hash(method),
            "formal_result_reuse": {
                "reused_from_commit": self.commit,
                "input_equivalence_hash": canonical_hash(
                    {
                        "task_id": task_id,
                        "context_hash": formal["context_hash"],
                        "candidate_pool_hash": formal["candidate_pool_hash"],
                        "formal_config_hash": formal["config_hash"],
                        "selected_memory_ids": list(selected_ids),
                        "reader_cache_key": method["reader"].get("cache_key"),
                        "judge_cache_key": method["judge"].get("cache_key"),
                    }
                ),
                "cache_replay": True,
                "source_result_path": str(
                    (
                        longmemeval_formal_output_root(self.commit, "test440")
                        / "tasks"
                        / safe_task_name(task_id)
                    ).relative_to(ROOT)
                ).replace("\\", "/"),
            },
            "formal_baselines": {
                condition_id: formal["methods"][condition_id]
                for condition_id in ("contextual_set", "contextual_verified")
            },
            "review": review.canonical_dict(),
            "review_cache": review_cache,
            "review_ablations": review_ablations,
            "reviewer_prompt": reviewer_prompt,
            "plans": [plan.to_dict() for plan in plans],
            "mechanism_ablations": mechanism_ablations,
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
            "api_usage": [record.to_dict() for record in usage_after[usage_before:]],
            "elapsed_seconds": perf_counter() - started,
        }

    def _task_artifacts(self, row: Mapping[str, Any]) -> Mapping[str, object]:
        source_task_root = (
            longmemeval_formal_output_root(self.commit, "test440")
            / "tasks"
            / safe_task_name(str(row["task_id"]))
        )
        artifacts: dict[str, object] = {
            "context.json": row["context"],
            "context_rendered.md": row["context_rendered"],
            "candidate_pool.json": row["candidate_pool"],
            "candidate_pool_hash.txt": str(row["candidate_pool_hash"]),
            "final_set.json": {
                "selected_memory_ids": row["selected_memory_ids"]
            },
            "contribution_review.json": row["review"],
            "review_ablations.json": row["review_ablations"],
            "proposed_rules.json": row["review"]["proposed_rules"],
            "intervention_plans.json": row["plans"],
            "mechanism_ablations.json": row["mechanism_ablations"],
            "rule_update.json": row["rule_update"],
            "formal_result_reuse.json": row["formal_result_reuse"],
            "usage.json": row["api_usage"],
            "config.json": row["config"],
            "config_hash.txt": str(row["config_hash"]),
            "git_commit.txt": str(row["git_commit"]),
            "status.json": {
                "status": "evaluated_pending_append",
                "task_id": row["task_id"],
            },
        }
        artifacts.update(load_formal_task_artifacts(source_task_root))
        if row.get("reviewer_prompt"):
            artifacts["reviewer_prompt.md"] = row["reviewer_prompt"]
            artifacts["reviewer_response.md"] = row["review"]["raw_markdown"]
        for condition_id, value in row["review_ablations"].items():
            prefix = f"review_ablations/{condition_id}"
            artifacts[f"{prefix}/review.json"] = value["review"]
            if value.get("reviewer_prompt"):
                artifacts[f"{prefix}/reviewer_prompt.md"] = value[
                    "reviewer_prompt"
                ]
                artifacts[f"{prefix}/reviewer_response.md"] = value["review"][
                    "raw_markdown"
                ]
        for index, intervention in enumerate(row["interventions"]):
            prefix = f"interventions/{index:03d}-{intervention['plan_id']}"
            trace = intervention["artifact_trace"]
            artifacts[f"{prefix}/variant.json"] = {
                "plan_id": intervention["plan_id"],
                "variant": intervention["variant"],
                "active_memory_ids": intervention["active_memory_ids"],
            }
            artifacts[f"{prefix}/reader_prompt.md"] = trace["reader_prompt"]
            artifacts[f"{prefix}/reader_response.md"] = trace["reader_response"]
            artifacts[f"{prefix}/reader_result.json"] = intervention["reader"]
            artifacts[f"{prefix}/judge_prompt.md"] = trace["judge_prompt"]
            artifacts[f"{prefix}/judge_response.md"] = trace["judge_response"]
            artifacts[f"{prefix}/judge_result.json"] = intervention["judge"]
            artifacts[f"{prefix}/metrics.json"] = intervention["metrics"]
        return artifacts

    def _write_progress(
        self,
        *,
        status: str,
        completed: int,
        failed: int,
        last_successful_task: str | None,
        current_task: str | None,
        started_at: float,
    ) -> None:
        expected = len(self.audit_manifest["ids"])
        atomic_json(
            self.output_root / "progress.json",
            {
                "status": status,
                "stage": "LongMemEval member-relation attribution",
                "completed": completed,
                "failed": failed,
                "expected": expected,
                "progress": completed / max(expected, 1),
                "last_successful_task": last_successful_task,
                "current_task": current_task,
                "elapsed_seconds": perf_counter() - started_at,
                "config_hash": self.config_hash,
                "git_commit": self.commit,
            },
        )

    def run(self, *, limit: int | None = None) -> int:
        started_at = perf_counter()
        path = self.output_root / "results.jsonl"
        existing_rows = jsonl_rows(path)
        existing = {str(row["task_id"]): row for row in existing_rows}
        if len(existing) != len(existing_rows) or any(
            row.get("protocol") != PROTOCOL
            or row.get("git_commit") != self.commit
            or row.get("config_hash") != self.config_hash
            for row in existing_rows
        ):
            raise ValueError("attribution results mix tasks, commits, protocols, or configurations")
        pending = [task_id for task_id in self.audit_manifest["ids"] if task_id not in existing]
        if limit is not None:
            pending = pending[:limit]
        completed = 0
        failures = []
        repeated_signature = None
        repeated_count = 0
        last_success = next(reversed(existing), None)
        self._write_progress(
            status="running",
            completed=len(existing),
            failed=0,
            last_successful_task=last_success,
            current_task=pending[0] if pending else None,
            started_at=started_at,
        )
        for task_id in pending:
            self._write_progress(
                status="running",
                completed=len(existing) + completed,
                failed=len(failures),
                last_successful_task=last_success,
                current_task=task_id,
                started_at=started_at,
            )
            try:
                row = self._run_task(task_id)
                task_root = write_task_artifacts(
                    self.output_root,
                    task_id=task_id,
                    artifacts=self._task_artifacts(row),
                )
                evidence_path = task_root / "validation_evidence.jsonl"
                recorded = {
                    canonical_hash(value) for value in jsonl_rows(evidence_path)
                }
                for value in row["validation_evidence"]:
                    if canonical_hash(value) not in recorded:
                        append_jsonl(evidence_path, value)
                append_jsonl(path, row)
                atomic_json(
                    task_root / "status.json",
                    {"status": "complete", "task_id": task_id},
                )
                completed += 1
                last_success = task_id
                repeated_signature = None
                repeated_count = 0
                write_relation_attribution_report(
                    output_root=self.output_root,
                    report_path=ROOT / "reports" / "live" / "成员关系归因进度.md",
                )
                write_live_api_cost_report(self.commit)
                if len(existing) + completed == len(self.audit_manifest["ids"]):
                    write_relation_attribution_report(
                        output_root=self.output_root,
                        report_path=REPORT_PATH,
                    )
            except Exception as error:
                signature = (type(error).__name__, str(error))
                repeated_count = (
                    repeated_count + 1 if signature == repeated_signature else 1
                )
                repeated_signature = signature
                failure = {
                    "status": "incomplete",
                    "task_id": task_id,
                    "git_commit": self.commit,
                    "config_hash": self.config_hash,
                    "error_type": type(error).__name__,
                    "error": str(error),
                    "last_successful_task": last_success,
                }
                append_jsonl(self.output_root / "failures.jsonl", failure)
                atomic_json(
                    self.output_root / "tasks" / safe_task_name(task_id) / "status.json",
                    failure,
                )
                failures.append(failure)
                if repeated_count >= 2:
                    record_change(
                        ROOT / "reports" / "live" / "change_log.md",
                        event_type="systemic_failure",
                        commit=self.commit,
                        config_hash=self.config_hash,
                        detail=f"Attribution stopped after repeated {signature[0]} at {task_id}",
                    )
                    break
        complete_count = len(existing) + completed
        self._write_progress(
            status=(
                "incomplete_failures_require_repair"
                if failures
                else "complete"
                if complete_count == len(self.audit_manifest["ids"])
                else "paused"
            ),
            completed=complete_count,
            failed=len(failures),
            last_successful_task=last_success,
            current_task=None,
            started_at=started_at,
        )
        if failures:
            raise RuntimeError("relation attribution has isolated failures")
        if complete_count == len(self.audit_manifest["ids"]):
            write_relation_attribution_report(
                output_root=self.output_root,
                report_path=REPORT_PATH,
            )
        return completed


def _real_model_factory():
    router = _configure_siliconflow()
    from llm.controller import LLM

    def factory(task_id: str, role: str):
        return RoutedExplicitModel(
            router,
            lambda key: LLM(api_key=key),
            MODEL_ID,
        )

    return factory


def run_cli(*, limit: int | None = None, allow_attribution: bool = False) -> int:
    if not allow_attribution:
        raise RuntimeError("relation attribution requires --allow-attribution")
    commit = git_commit(require_clean=True)
    audit = load_audit_manifest()
    main_root = longmemeval_formal_output_root(commit, "test440")
    formal_rows = jsonl_rows(main_root / "results.jsonl")
    if len(formal_rows) != 440:
        raise RuntimeError("attribution starts only after one complete 440-task run")
    manifest = json.loads((ROOT / "manifests" / "longmemeval_test_440.json").read_text(encoding="utf-8"))
    input_root = scientific_input_root(manifest, "main_test")
    online_values = json.loads((input_root / "online.json").read_text(encoding="utf-8"))
    assert_online_only(online_values)
    online = {value["task_id"]: to_online_task(value) for value in online_values}
    evaluation = json.loads((input_root / "evaluation.json").read_text(encoding="utf-8"))

    def evaluation_loader(task_id: str) -> Mapping[str, Any]:
        return {"answer": evaluation[task_id]["answer"]}

    runner = RelationAttributionRunner(
        commit=commit,
        audit_manifest=audit,
        formal_rows=formal_rows,
        online_tasks=online,
        evaluation_loader=evaluation_loader,
        output_root=relation_attribution_output_root(commit),
        model_factory=_real_model_factory(),
    )
    record_change(
        ROOT / "reports" / "live" / "change_log.md",
        event_type="formal_run_commit",
        commit=commit,
        config_hash=runner.config_hash,
        detail="LongMemEval attribution formal entry selected",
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
