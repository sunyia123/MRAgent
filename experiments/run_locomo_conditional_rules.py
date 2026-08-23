from __future__ import annotations

import argparse
import hashlib
import json
import os
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from time import perf_counter
from typing import Any, Callable, Mapping, Sequence

from adapters.context.locomo import LoCoMoContextAdapter
from adapters.datasets.locomo import LoCoMoAdapter
from adapters.memory.raw_turn_backend import RawTurnMemoryBackend
from experience_control.audit import ContextPreservingInterventionValidator
from experience_control.context import ContextBuilder
from experience_control.context.renderer import render_context
from experience_control.core.feature_flags import MethodFeatures
from experience_control.core.models import CandidatePool, MemoryBundle, OnlineTask, ReaderResult, TaskBrief
from experience_control.core.usage_rules import (
    ConditionalUsageRule,
    RuleCondition,
    RuleParticipant,
    SetContributionReview,
    ValidationEvidence,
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
    SetContributionReviewer,
    SetRuleProposer,
    RuleValidationOrchestrator,
    RuleUpdatePolicy,
)
from experience_control.pipeline import ContextualSelectionPipeline
from experience_control.prompts.concepts import CONCEPT_CONTRACT_VERSION
from experience_control.prompts.contracts import PROMPT_CONTRACT_VERSION
from experience_control.reader import (
    CONTEXTUAL_READER_PROMPT_VERSION,
    ContentCachedReader,
    FixedReader,
)
from experience_control.reporting.locomo_conditional_rules import (
    write_locomo_conditional_report,
)
from experience_control.reporting.change_log import record_change
from experience_control.reporting.task_artifacts import (
    atomic_json,
    safe_task_name,
    write_task_artifacts,
)
from experience_control.retrieval import EmbeddingCache
from experience_control.retrieval.hybrid_retriever import HybridRetriever, RETRIEVAL_POLICY
from experience_control.retrieval.token_chunker import PREPROCESSING_VERSION, TokenChunker
from experience_control.rules import RuleConsolidator, RuleMatcher, UsageRuleStore
from experience_control.rules.matcher import MATCHER_VERSION
from experience_control.selection.contextual_set_selector import (
    PROMPT_VERSION as SELECTOR_PROMPT_VERSION,
    ContextualSetSelector,
)
from experience_control.selection.contextual_set_verifier import (
    PROMPT_VERSION as VERIFIER_PROMPT_VERSION,
    ContextualSetVerifier,
)
from experience_control.selection.token_counter import TOKEN_COUNTER_VERSION
from experience_control.storage import CachedMarkdownModel
from experiments.ablation_registry import BY_ID, LOCOMO_CONDITIONS
from experiments.run_longmemeval_nested import ExplicitModel, _configure_siliconflow
from experiments.run_longmemeval_set_selection import QUERY_PREPROCESSING_VERSION
from experiments.report_contextual_results import write_live_api_cost_report
from experiments.scientific_common import (
    EMBEDDING_MODEL_ID,
    MODEL_ID,
    ROOT,
    TEMPERATURE,
    append_jsonl,
    assert_online_only,
    canonical_hash,
    git_commit,
    jsonl_rows,
)


PROTOCOL = "locomo-conditional-rules-v2"
CALL_EVIDENCE = {
    "contextual_selector": "条件化规则迁移的集合选择结果",
    "contextual_verifier": "迁移任务的集合充分性验证",
    "reader": "条件匹配、条件不匹配与无关任务结果",
    "judge": "条件化与选择性迁移评价",
    "set_reviewer": "共享源问题的集合贡献复盘与规则提议",
    "rule_validation_reader": "稀疏规则受控重放的任务执行",
    "rule_validation_judge": "稀疏规则受控重放的结果判定",
    "embedding": "LoCoMo 候选召回与成本分析",
}
TRANSFER_MANIFEST = ROOT / "manifests" / "locomo_conditional_transfer_chains.json"
REPORT_PATH = ROOT / "reports" / "LoCoMo_条件化经验使用规则与选择性迁移_正式结果.md"


@dataclass(frozen=True)
class LoCoMoConditionalConfig:
    retrieval_depth: int = 50
    candidate_k: int = 12
    selected_k: int = 4
    selected_token_limit: int = 2048
    rrf_k: int = 60
    max_relation_claims: int = 4
    verification_confidence_threshold: float = 0.7
    max_parse_retries: int = 2
    priority_step: float = 0.0001
    max_matched_rules: int = 8
    max_relation_expansion_candidates: int = 4
    random_seed: int = 20260822
    model_id: str = MODEL_ID
    embedding_model_id: str = EMBEDDING_MODEL_ID
    temperature: float = TEMPERATURE
    chunker_version: str = PREPROCESSING_VERSION
    query_preprocessing_version: str = QUERY_PREPROCESSING_VERSION
    token_counter_version: str = TOKEN_COUNTER_VERSION

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class RuleBranch:
    condition_id: str
    persisted_rules: tuple[ConditionalUsageRule, ...]
    generated_rules: tuple[ConditionalUsageRule, ...]
    numeric_priorities: Mapping[str, int]
    features: MethodFeatures


def _shuffled_rules(
    rules: Sequence[ConditionalUsageRule],
    selected_memory_ids: Sequence[str],
) -> tuple[ConditionalUsageRule, ...]:
    ids = tuple(selected_memory_ids)
    rotated = ids[1:] + ids[:1] if len(ids) > 1 else ids
    mapping = dict(zip(ids, rotated))
    values = []
    for rule in rules:
        participants = tuple(
            replace(
                participant,
                memory_id=mapping.get(participant.memory_id, participant.memory_id),
            )
            for participant in rule.participants
        )
        conditions = tuple(
            replace(condition, value=f"shuffled:{condition.value}")
            for condition in rule.conditions
        ) or (RuleCondition("environment.shuffled_binding", "eq", True),)
        values.append(
            replace(
                rule,
                rule_id=f"{rule.rule_id}-shuffled",
                participants=participants,
                conditions=conditions,
            )
        )
    return tuple(values)


def build_rule_branches(
    review: SetContributionReview,
    tentative_rules: Sequence[ConditionalUsageRule],
    updated_rules: Sequence[ConditionalUsageRule],
    selected_memory_ids: Sequence[str],
    *,
    source_correct: bool,
) -> tuple[RuleBranch, ...]:
    tentative = tuple(tentative_rules)
    updated = tuple(updated_rules)
    validated = tuple(rule for rule in updated if rule.status == "validated")
    priorities = {
        item.memory_id: {
            "helpful": 1,
            "no_clear_effect": 0,
            "misleading": -1,
        }[item.label]
        for item in review.member_attributions
    }
    shared = {
        memory_id: (1 if source_correct else -1)
        for memory_id in selected_memory_ids
    }
    unconditional = tuple(
        replace(rule, conditions=(), task_scope=()) for rule in validated
    )
    shuffled = _shuffled_rules(updated, selected_memory_ids)
    values = {
        "no_writeback": ((), (), {}, BY_ID["no_writeback"].features),
        "shared_feedback": ((), (), shared, BY_ID["shared_feedback"].features),
        "numeric_priority": ((), (), priorities, BY_ID["numeric_priority"].features),
        "unconditional_rules": (unconditional, unconditional, {}, BY_ID["unconditional_rules"].features),
        "tentative_rules": (tentative, tentative, {}, BY_ID["tentative_rules"].features),
        "validated_rules": (validated, validated, {}, BY_ID["validated_rules"].features),
        "validated_expansion": (validated, validated, {}, BY_ID["validated_expansion"].features),
        "shuffled_bindings": (shuffled, shuffled, {}, BY_ID["shuffled_bindings"].features),
    }
    return tuple(
        RuleBranch(condition.condition_id, *values[condition.condition_id])
        for condition in LOCOMO_CONDITIONS
    )


def load_transfer_manifest(path: Path = TRANSFER_MANIFEST) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    all_chain_ids = {
        str(chain["chain_id"])
        for chains in value.get("chains", {}).values()
        for chain in chains
    }
    mechanism_ids = tuple(
        str(item)
        for item in value.get("mechanism_subset", {}).get("chain_ids", ())
    )
    if (
        value.get("dataset") != "LoCoMo"
        or value.get("manifest_version") != 2
        or value.get("status") != "frozen_before_method_results"
        or tuple(value.get("development_conversations", ())) != ("conv-26", "conv-30")
        or len(value.get("unseen_test_conversations", ())) != 8
        or not mechanism_ids
        or not set(mechanism_ids).issubset(all_chain_ids)
    ):
        raise ValueError("invalid frozen LoCoMo conditional-transfer manifest")
    return value


def _brief(task: OnlineTask) -> TaskBrief:
    return TaskBrief(
        task.task_id,
        "Answer from the final selected experience set.",
        (), (),
        ("No gold answer, official evidence, category, or Judge result is visible online.",),
        task.temporal_anchor,
        task.question,
    )


def _result_value(value) -> dict[str, object]:
    return {
        **asdict(value.result),
        "cache_key": value.cache_key,
        "cached": value.cached,
    }


def _prompt_markdown(contract) -> str:
    return contract.system_prompt + "\n\n" + contract.user_prompt


def _messages_markdown(messages: Sequence[Mapping[str, str]]) -> str:
    return "\n\n".join(
        f"## {message['role'].title()}\n\n{message['content']}"
        for message in messages
    )


class LoCoMoConditionalRuleRunner:
    def __init__(
        self,
        *,
        split: str,
        commit: str,
        transfer_manifest: Mapping[str, Any],
        tasks: Mapping[str, OnlineTask],
        evaluation_loader: Callable[[str], Mapping[str, Any]],
        output_root: Path,
        embedder,
        tokenizer,
        model_factory,
        config: LoCoMoConditionalConfig | None = None,
    ):
        if split not in {"development", "main_test"}:
            raise ValueError("split must be development or main_test")
        self.split = split
        self.commit = commit
        self.tasks = dict(tasks)
        self.evaluation_loader = evaluation_loader
        self.output_root = Path(output_root)
        self.embedder = embedder
        self.tokenizer = tokenizer
        self.model_factory = model_factory
        self.config = config or LoCoMoConditionalConfig()
        self.conversations = tuple(
            transfer_manifest[
                "development_conversations" if split == "development" else "unseen_test_conversations"
            ]
        )
        question_keys = (
            "source_question_id", "matched_question_id",
            "mismatched_question_id", "unrelated_question_id",
        )
        keys = ("chain_id", *question_keys)
        self.manifest = {
            "chains": {
                conversation: tuple(
                    {key: str(chain[key]) for key in keys}
                    for chain in transfer_manifest["chains"][conversation]
                )
                for conversation in self.conversations
            }
        }
        self.mechanism_subset_chain_ids = frozenset(
            str(value)
            for value in transfer_manifest.get("mechanism_subset", {}).get(
                "chain_ids", ()
            )
        )
        if not self.mechanism_subset_chain_ids:
            raise ValueError("LoCoMo manifest must freeze a mechanism subset")
        required = {
            chain[key]
            for conversation in self.conversations
            for chain in self.manifest["chains"][conversation]
            for key in question_keys
        }
        if not required.issubset(self.tasks):
            raise ValueError("online tasks do not cover the frozen transfer chains")
        for task_id in required:
            assert_online_only(asdict(self.tasks[task_id]))
        self.usage = UsageRecorder(self.output_root / "usage.jsonl")
        self.embedding_usage_path = self.output_root / "embedding_usage.jsonl"
        self.embedding_cache = EmbeddingCache(
            ROOT / "runs" / "scientific" / "cache" / "embeddings"
        )
        self.retriever = HybridRetriever(
            candidate_k=self.config.retrieval_depth,
            rrf_k=self.config.rrf_k,
        )
        self.config_payload = {
            "protocol": PROTOCOL,
            "git_commit": commit,
            "split": split,
            "manifest": "manifests/locomo_conditional_transfer_chains.json",
            "manifest_hash": canonical_hash(transfer_manifest),
            "config": self.config.to_dict(),
            "conditions": {
                condition.condition_id: condition.features.to_dict()
                for condition in LOCOMO_CONDITIONS
            },
            "source_computation": "shared_once_before_rule_branches",
            "prompt_versions": {
                "selector": SELECTOR_PROMPT_VERSION,
                "verifier": VERIFIER_PROMPT_VERSION,
                "reader": CONTEXTUAL_READER_PROMPT_VERSION,
                "judge": "judge-markdown-v1",
                "reviewer": CONTEXTUAL_PROMPT_VERSION,
            },
            "concept_contract_version": CONCEPT_CONTRACT_VERSION,
            "prompt_contract_version": PROMPT_CONTRACT_VERSION,
            "retrieval_policy": RETRIEVAL_POLICY,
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
            evidence_target=CALL_EVIDENCE.get(role),
        )
        return CachedMarkdownModel(
            tracked,
            self.output_root / "raw_trace.jsonl",
            model_id=self.config.model_id,
            prompt_version=prompt_version,
        )

    def _reader(self, task_id: str, *, role: str = "reader") -> ContentCachedReader:
        return ContentCachedReader(
            self._model(task_id, role, CONTEXTUAL_READER_PROMPT_VERSION),
            self.output_root / "cache" / "reader_results.jsonl",
            model_id=self.config.model_id,
            temperature=self.config.temperature,
            max_retries=self.config.max_parse_retries,
            prompt_version=CONTEXTUAL_READER_PROMPT_VERSION,
        )

    def _judge(self, task_id: str, *, role: str = "judge") -> JudgeRunner:
        return JudgeRunner(
            self.model_factory(task_id, role),
            self.output_root / "cache" / "judge_results.jsonl",
            usage_recorder=self.usage,
            temperature=self.config.temperature,
            max_parse_retries=self.config.max_parse_retries,
            judge_id="fixed-markdown-judge",
            model_id=self.config.model_id,
            usage_role=role,
            evidence_target=CALL_EVIDENCE[role],
        )

    def _pool(
        self,
        task: OnlineTask,
        numeric_priorities: Mapping[str, int],
    ):
        os.environ["EXPERIENCE_EMBEDDING_USAGE_LOG_PATH"] = str(self.embedding_usage_path)
        os.environ["EXPERIENCE_EMBEDDING_TASK_ID"] = task.task_id
        os.environ["EXPERIENCE_EMBEDDING_EVIDENCE_TARGET"] = CALL_EVIDENCE[
            "embedding"
        ]
        bundles = RawTurnMemoryBackend().build(task)
        chunked = TokenChunker(self.tokenizer).chunk(bundles)
        turns = self.embedding_cache.texts(
            [chunk.text for chunk in chunked.chunks],
            model=self.config.embedding_model_id,
            preprocessing_version=self.config.chunker_version,
            embedder=self.embedder,
            batch_size=96,
            normalize=True,
        )
        query = self.embedding_cache.texts(
            [task.question],
            model=self.config.embedding_model_id,
            preprocessing_version=self.config.query_preprocessing_version,
            embedder=self.embedder,
            batch_size=1,
            normalize=True,
        )
        retrieval = self.retriever.retrieve(
            task_id=task.task_id,
            question=task.question,
            temporal_anchor=task.temporal_anchor,
            chunked=chunked,
            chunk_embeddings=turns.vectors,
            query_embedding=query.vectors,
        )
        ranked = tuple(
            replace(
                bundle,
                retrieval_scores={
                    **bundle.retrieval_scores,
                    "numeric_priority_delta": numeric_priorities.get(bundle.memory_id, 0) * self.config.priority_step,
                },
            )
            for bundle in retrieval.ranked_bundles
        )
        ranked = tuple(
            bundle for _, bundle in sorted(
                enumerate(ranked),
                key=lambda item: (
                    -float(item[1].retrieval_scores.get("rrf", 0.0))
                    - float(item[1].retrieval_scores.get("numeric_priority_delta", 0.0)),
                    item[0],
                ),
            )
        )
        pool = CandidatePool(
            task.task_id,
            ranked[: self.config.candidate_k],
            self.config.candidate_k,
            f"{retrieval.pool.retrieval_policy}+numeric-priority-control-v1",
            retrieval.pool.source_commit,
        )
        return pool, ranked, {
            "turn_cache_hits": list(turns.cache_hits),
            "query_cache_hit": query.cache_hit,
            "highest_chunk_ids": list(retrieval.highest_chunk_ids),
        }

    def _execute_online(self, task: OnlineTask, branch: RuleBranch):
        context = ContextBuilder(LoCoMoContextAdapter()).build(task)
        pool, ranked, retrieval = self._pool(task, branch.numeric_priorities)
        selector = ContextualSetSelector(
            self._model(task.task_id, "contextual_selector", SELECTOR_PROMPT_VERSION),
            temperature=self.config.temperature,
            max_parse_retries=self.config.max_parse_retries,
            confidence_threshold=self.config.verification_confidence_threshold,
        )
        verifier = ContextualSetVerifier(
            self._model(task.task_id, "contextual_verifier", VERIFIER_PROMPT_VERSION),
            temperature=self.config.temperature,
            max_parse_retries=self.config.max_parse_retries,
        )
        pipeline = ContextualSelectionPipeline(
            selector, verifier,
            matcher=RuleMatcher(max_matches=self.config.max_matched_rules),
            candidate_k=self.config.candidate_k,
            priority_step=self.config.priority_step,
            max_relation_expansion_candidates=(
                self.config.max_relation_expansion_candidates
            ),
        )
        preparation = pipeline.prepare(
            context,
            pool,
            branch.persisted_rules,
            features=branch.features,
            ranked_candidates=ranked,
            retrieval_trace=retrieval,
        )
        selection = pipeline.run(
            task,
            preparation,
            features=branch.features,
            max_selected_memories=self.config.selected_k,
            max_selected_tokens=self.config.selected_token_limit,
            max_relation_claims=self.config.max_relation_claims,
        )
        reader = self._reader(task.task_id).answer(
            _brief(task), selection.final_bundles, context=preparation.context
        )
        return {
            "task": task,
            "context": preparation.context,
            "candidate_pool": preparation.candidate_pool,
            "matched_rules": preparation.matched_rules,
            "selection": selection,
            "reader": reader,
            "retrieval": retrieval,
        }

    def _evaluate(self, online, condition_id: str) -> dict[str, Any]:
        task = online["task"]
        label = dict(self.evaluation_loader(task.task_id))
        judged = self._judge(task.task_id).evaluate_offline(
            task_id=f"{task.task_id}:{condition_id}",
            question=task.question,
            reference_answer=str(label["answer"]),
            predicted_answer=online["reader"].result.answer,
            language=online["context"].language,
        )
        evidence = set(str(value) for value in label.get("evidence", ()))
        selected_turns = {
            turn_id
            for bundle in online["selection"].final_bundles
            for turn_id in bundle.source_turn_ids
        }
        expanded_ids = set(online["selection"].preparation.expanded_memory_ids)
        expanded_turns = {
            turn_id
            for bundle in online["candidate_pool"].candidates
            if bundle.memory_id in expanded_ids
            for turn_id in bundle.source_turn_ids
        }
        ordered_bundles = tuple(
            sorted(
                online["selection"].final_bundles,
                key=lambda bundle: bundle.memory_id,
            )
        )
        selector_run = online["selection"].selection
        verifier_run = online["selection"].verification
        return {
            "task_id": task.task_id,
            "selected_memory_ids": [
                bundle.memory_id for bundle in online["selection"].final_bundles
            ],
            "matched_rule_ids": [
                match.rule.rule_id for match in online["matched_rules"]
            ],
            "expanded_memory_ids": list(online["selection"].preparation.expanded_memory_ids),
            "selection": online["selection"].selection.to_dict(),
            "verification": online["selection"].verification.to_dict(),
            "reader": _result_value(online["reader"]),
            "judge": asdict(judged),
            "metrics": {
                "answer_f1": answer_f1(online["reader"].result.answer, str(label["answer"])),
                "evidence_recall": (
                    None if not evidence else len(evidence & selected_turns) / len(evidence)
                ),
                "rule_expansion_candidate_hit": (
                    None
                    if not evidence or not expanded_ids
                    else bool(evidence & expanded_turns)
                ),
            },
            "artifact_trace": {
                "context": online["context"].canonical_dict(),
                "context_rendered": render_context(online["context"]),
                "candidate_pool": online["candidate_pool"].to_dict(),
                "candidate_pool_hash": canonical_hash(
                    online["candidate_pool"].to_dict()
                ),
                "matched_rules": [
                    {
                        "rule": match.rule.canonical_dict(),
                        "match_score": match.match_score,
                    }
                    for match in online["matched_rules"]
                ],
                "retrieval": online["retrieval"],
                "selector_prompt": _prompt_markdown(selector_run.contract),
                "selector_response": selector_run.raw_attempts[-1],
                "verifier_prompt": (
                    None
                    if verifier_run.contract is None
                    else _prompt_markdown(verifier_run.contract)
                ),
                "verifier_response": (
                    None
                    if not verifier_run.raw_attempts
                    else verifier_run.raw_attempts[-1]
                ),
                "reader_prompt": _messages_markdown(
                    FixedReader.render_messages(
                        _brief(task), ordered_bundles, context=online["context"]
                    )
                ),
                "reader_response": online["reader"].result.raw_response,
                "judge_prompt": _messages_markdown(
                    JudgeRunner.render_messages(
                        task.question,
                        str(label["answer"]),
                        online["reader"].result.answer,
                        online["context"].language,
                    )
                ),
                "judge_response": judged.raw_response,
            },
        }

    def _validate_source_rule(
        self,
        *,
        task: OnlineTask,
        online: Mapping[str, Any],
        source_result: Mapping[str, Any],
        proposed_rules: Sequence[ConditionalUsageRule],
    ) -> tuple[dict[str, object] | None, tuple[ValidationEvidence, ...], list[dict[str, object]]]:
        selected_ids = tuple(
            bundle.memory_id for bundle in online["selection"].final_bundles
        )
        relation_claims = online["selection"].verification.result.relation_claims
        planned = RuleValidationOrchestrator(max_intervention_sets=3).plan(
            task_id=task.task_id,
            pool=online["candidate_pool"],
            selected_memory_ids=selected_ids,
            proposed_rules=proposed_rules,
            selection_relation_claims=relation_claims,
        )
        if planned is None:
            return None, (), []
        label = dict(self.evaluation_loader(task.task_id))
        evidence_turns = set(str(value) for value in label.get("evidence", ()))
        by_id = {
            bundle.memory_id: bundle for bundle in online["candidate_pool"].candidates
        }
        rows: list[dict[str, object]] = []
        reader_keys = []
        judge_keys = []
        variant_metrics: dict[str, dict[str, float]] = {}
        for variant in planned.intervention.variants:
            bundles = tuple(by_id[memory_id] for memory_id in variant.active_memory_ids)
            execution_id = f"{task.task_id}:{planned.intervention.plan_id}:{variant.name}"
            reader = self._reader(
                execution_id, role="rule_validation_reader"
            ).answer(_brief(task), bundles, context=online["context"])
            judged = self._judge(
                execution_id, role="rule_validation_judge"
            ).evaluate_offline(
                task_id=execution_id,
                question=task.question,
                reference_answer=str(label["answer"]),
                predicted_answer=reader.result.answer,
                language=online["context"].language,
            )
            selected_turns = {
                turn_id for bundle in bundles for turn_id in bundle.source_turn_ids
            }
            metrics = {
                "judge": float(judged.correct),
                "f1": answer_f1(reader.result.answer, str(label["answer"])),
            }
            if evidence_turns:
                metrics["evidence_hit"] = len(
                    evidence_turns.intersection(selected_turns)
                ) / len(evidence_turns)
            variant_metrics[variant.name] = metrics
            reader_keys.append(reader.cache_key)
            judge_keys.append(judged.cache_key)
            rows.append(
                {
                    "plan_id": planned.intervention.plan_id,
                    "variant": variant.name,
                    "active_memory_ids": list(variant.active_memory_ids),
                    "reader": _result_value(reader),
                    "judge": asdict(judged),
                    "metrics": metrics,
                }
            )
        baseline_metrics = {
            "judge": float(bool(source_result["judge"]["correct"])),
            "f1": float(source_result["metrics"]["answer_f1"]),
        }
        if source_result["metrics"].get("evidence_recall") is not None:
            baseline_metrics["evidence_hit"] = float(
                source_result["metrics"]["evidence_recall"]
            )
        validation = ContextPreservingInterventionValidator().assess(
            planned.intervention,
            task_id=task.task_id,
            context=online["context"],
            baseline_metrics=baseline_metrics,
            variant_metrics=variant_metrics,
            reader_cache_keys=reader_keys,
            judge_cache_keys=judge_keys,
        )
        return planned.to_dict(), (validation,), rows

    def _persist_branch(self, chain_id: str, branch: RuleBranch) -> RuleBranch:
        if not branch.features.persist_rules or not branch.persisted_rules:
            return branch
        root = self.output_root / "rule_branches" / hashlib.sha256(chain_id.encode()).hexdigest()[:16] / branch.condition_id
        store = UsageRuleStore(root)
        existing = {rule.signature(): rule for rule in store.latest_rules(include_retired=True)}
        for rule in branch.persisted_rules:
            if rule.signature() not in existing:
                store.append_rule(rule)
        return replace(branch, persisted_rules=store.latest_rules())

    def _run_chain(self, conversation_id: str, chain: Mapping[str, Any]) -> dict[str, Any]:
        started = perf_counter()
        usage_before = len(self.usage.records())
        embedding_before = len(jsonl_rows(self.embedding_usage_path))
        source_task = self.tasks[str(chain["source_question_id"])]
        source_branch = RuleBranch(
            "shared_source", (), (), {},
            MethodFeatures(locale="en-US"),
        )
        source_online = self._execute_online(source_task, source_branch)
        source_result = self._evaluate(source_online, "shared_source")
        relation_claims = source_online["selection"].verification.result.relation_claims
        if source_online["selection"].final_bundles:
            cached_review = ContentCachedSetContributionReviewer(
                self._model(
                    source_task.task_id,
                    "set_reviewer",
                    CONTEXTUAL_PROMPT_VERSION,
                ),
                self.output_root / "cache" / "reviewer_results.jsonl",
                model_id=self.config.model_id,
                temperature=self.config.temperature,
                max_parse_retries=self.config.max_parse_retries,
            ).review(
                source_task,
                source_online["context"],
                source_online["selection"].final_bundles,
                source_online["reader"].result,
                result_correct=bool(source_result["judge"]["correct"]),
                relation_claims=relation_claims,
            )
            review = cached_review.review
            review_cache = {"cache_key": cached_review.cache_key, "cached": cached_review.cached}
            review_contract = SetContributionReviewer.render_contextual_contract(
                source_task,
                source_online["context"],
                source_online["selection"].final_bundles,
                source_online["reader"].result,
                result_correct=bool(source_result["judge"]["correct"]),
                relation_claims=relation_claims,
            )
            reviewer_prompt = _prompt_markdown(review_contract)
        else:
            review = SetContributionReview((), (), (), "")
            review_cache = None
            reviewer_prompt = None
        source_label = dict(self.evaluation_loader(source_task.task_id))
        proposals = SetRuleProposer().propose(
            review,
            task_id=source_task.task_id,
            selected_memory_ids=[
                bundle.memory_id for bundle in source_online["selection"].final_bundles
            ],
            locale=source_online["context"].language,
            forbidden_texts=(
                source_task.question,
                str(source_label["answer"]),
                source_online["reader"].result.answer,
            ),
        ) if review.proposed_rules else None
        selected_ids = [
            bundle.memory_id for bundle in source_online["selection"].final_bundles
        ]
        tentative_rules = () if proposals is None else proposals.rules
        validation_plan, validation_evidence, intervention_rows = (
            self._validate_source_rule(
                task=source_task,
                online=source_online,
                source_result=source_result,
                proposed_rules=tentative_rules,
            )
            if tentative_rules
            else (None, (), [])
        )
        source_store = UsageRuleStore(
            self.output_root
            / "tasks"
            / safe_task_name(str(chain["chain_id"]))
            / "source"
            / "rule_store"
        )
        existing_source_rules = source_store.latest_rules(include_retired=True)
        if proposals is None:
            updated_rules = ()
            rule_update_result = {
                "written_rules": [],
                "retired_rule_ids": [],
                "skipped_rule_ids": [],
                "validation_ids": [],
                "cache_replay": False,
            }
        elif existing_source_rules:
            if {rule.signature() for rule in existing_source_rules} != {
                rule.signature() for rule in tentative_rules
            }:
                raise ValueError("source rule store does not match current proposals")
            updated_rules = existing_source_rules
            rule_update_result = {
                "written_rules": [rule.canonical_dict() for rule in updated_rules],
                "retired_rule_ids": [
                    rule.rule_id for rule in updated_rules if rule.status == "retired"
                ],
                "skipped_rule_ids": [],
                "validation_ids": [
                    value
                    for rule in updated_rules
                    for value in rule.validation_ids
                ],
                "cache_replay": True,
            }
        else:
            update = RuleUpdatePolicy(
                RuleConsolidator(source_store)
            ).apply_proposals(
                proposals,
                task_id=source_task.task_id,
                evidence=validation_evidence,
            )
            updated_rules = update.written_rules
            rule_update_result = {
                "written_rules": [rule.canonical_dict() for rule in update.written_rules],
                "retired_rule_ids": list(update.retired_rule_ids),
                "skipped_rule_ids": list(update.skipped_rule_ids),
                "validation_ids": list(update.validation_ids),
                "cache_replay": False,
            }
        branches = build_rule_branches(
            review,
            tentative_rules,
            updated_rules,
            selected_ids,
            source_correct=bool(source_result["judge"]["correct"]),
        )
        if str(chain["chain_id"]) not in self.mechanism_subset_chain_ids:
            branches = tuple(
                branch
                for branch in branches
                if branch.condition_id != "unconditional_rules"
            )
        target_ids = {
            "matched": str(chain["matched_question_id"]),
            "mismatched": str(chain["mismatched_question_id"]),
            "unrelated": str(chain["unrelated_question_id"]),
        }
        online_outputs = {}
        persisted_branches = {}
        # All downstream Readers complete before any downstream evaluation labels are read.
        for branch in branches:
            persisted = self._persist_branch(str(chain["chain_id"]), branch)
            persisted_branches[branch.condition_id] = persisted
            online_outputs[branch.condition_id] = {
                target: self._execute_online(self.tasks[task_id], persisted)
                for target, task_id in target_ids.items()
            }
        conditions = {
            condition_id: {
                target: self._evaluate(value, condition_id)
                for target, value in targets.items()
            }
            for condition_id, targets in online_outputs.items()
        }
        usage_after = self.usage.records()
        embedding_after = jsonl_rows(self.embedding_usage_path)
        return {
            "status": "complete",
            "protocol": PROTOCOL,
            "conversation_id": conversation_id,
            "chain_id": chain["chain_id"],
            "git_commit": self.commit,
            "config_hash": self.config_hash,
            "config": self.config_payload,
            "source": source_result,
            "source_review": review.canonical_dict(),
            "source_review_cache": review_cache,
            "source_reviewer_prompt": reviewer_prompt,
            "source_rules": [] if proposals is None else [rule.canonical_dict() for rule in proposals.rules],
            "validation_plan": validation_plan,
            "validation_evidence": [
                item.canonical_dict() for item in validation_evidence
            ],
            "validation_interventions": intervention_rows,
            "validated_rules": [
                rule.canonical_dict()
                for rule in updated_rules
                if rule.status == "validated"
            ],
            "contradicted_rules": [
                rule.canonical_dict()
                for rule in updated_rules
                if rule.contradiction_count > 0
            ],
            "inconclusive_rules": [
                rule.canonical_dict()
                for rule in updated_rules
                if validation_evidence
                and validation_evidence[0].verdict == "inconclusive"
                and validation_plan is not None
                and rule.rule_id == validation_plan["rule"]["rule_id"]
            ],
            "rule_update_result": rule_update_result,
            "branches": {
                condition_id: {
                    "display_name": BY_ID[condition_id].display_name,
                    "persisted_rules": [rule.canonical_dict() for rule in branch.persisted_rules],
                    "generated_rules": [rule.canonical_dict() for rule in branch.generated_rules],
                    "numeric_priorities": dict(branch.numeric_priorities),
                    "features": branch.features.to_dict(),
                }
                for condition_id, branch in persisted_branches.items()
            },
            "conditions": conditions,
            "api_usage": [
                record.to_dict() for record in usage_after[usage_before:]
            ] + list(embedding_after[embedding_before:]),
            "elapsed_seconds": perf_counter() - started,
        }

    def _chain_artifacts(self, row: Mapping[str, Any]) -> Mapping[str, object]:
        artifacts: dict[str, object] = {
            "config.json": row["config"],
            "config_hash.txt": str(row["config_hash"]),
            "git_commit.txt": str(row["git_commit"]),
            "usage.json": row["api_usage"],
            "source/contribution_review.json": row["source_review"],
            "source/proposed_rules.json": row["source_rules"],
            "source/tentative_rules.json": row["source_rules"],
            "source/validation_plan.json": row["validation_plan"],
            "source/validation_interventions.json": row["validation_interventions"],
            "source/validated_rules.json": row["validated_rules"],
            "source/contradicted_rules.json": row["contradicted_rules"],
            "source/inconclusive_rules.json": row["inconclusive_rules"],
            "source/rule_update_result.json": row["rule_update_result"],
            "status.json": {
                "status": "evaluated_pending_append",
                "chain_id": row["chain_id"],
            },
        }
        if row.get("source_reviewer_prompt"):
            artifacts["source/reviewer_prompt.md"] = row["source_reviewer_prompt"]
            artifacts["source/reviewer_response.md"] = row["source_review"][
                "raw_markdown"
            ]

        def add_execution(prefix: str, result: Mapping[str, Any]) -> None:
            trace = result["artifact_trace"]
            artifacts[f"{prefix}/context.json"] = trace["context"]
            artifacts[f"{prefix}/context_rendered.md"] = trace[
                "context_rendered"
            ]
            artifacts[f"{prefix}/candidate_pool.json"] = trace["candidate_pool"]
            artifacts[f"{prefix}/candidate_pool_hash.txt"] = trace[
                "candidate_pool_hash"
            ]
            artifacts[f"{prefix}/matched_rules.json"] = trace["matched_rules"]
            artifacts[f"{prefix}/retrieval_trace.json"] = trace["retrieval"]
            artifacts[f"{prefix}/selector_prompt.md"] = trace["selector_prompt"]
            artifacts[f"{prefix}/selector_response.md"] = trace[
                "selector_response"
            ]
            if trace.get("verifier_prompt"):
                artifacts[f"{prefix}/verifier_prompt.md"] = trace[
                    "verifier_prompt"
                ]
                artifacts[f"{prefix}/verifier_response.md"] = trace[
                    "verifier_response"
                ]
            artifacts[f"{prefix}/selection_result.json"] = result["selection"]
            artifacts[f"{prefix}/verification_result.json"] = result[
                "verification"
            ]
            artifacts[f"{prefix}/final_set.json"] = {
                "selected_memory_ids": result["selected_memory_ids"]
            }
            artifacts[f"{prefix}/reader_prompt.md"] = trace["reader_prompt"]
            artifacts[f"{prefix}/reader_response.md"] = trace["reader_response"]
            artifacts[f"{prefix}/reader_result.json"] = result["reader"]
            artifacts[f"{prefix}/judge_prompt.md"] = trace["judge_prompt"]
            artifacts[f"{prefix}/judge_response.md"] = trace["judge_response"]
            artifacts[f"{prefix}/judge_result.json"] = result["judge"]
            artifacts[f"{prefix}/metrics.json"] = result["metrics"]

        add_execution("source", row["source"])
        for condition_id, targets in row["conditions"].items():
            for target, result in targets.items():
                add_execution(f"conditions/{condition_id}/{target}", result)
        return artifacts

    def _write_progress(
        self,
        *,
        status: str,
        completed: int,
        failed: int,
        expected: int,
        last_successful_task: str | None,
        current_task: str | None,
        started_at: float,
    ) -> None:
        atomic_json(
            self.output_root / "progress.json",
            {
                "status": status,
                "stage": f"LoCoMo {self.split} conditional-rule transfer",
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
        existing = {str(row["chain_id"]): row for row in existing_rows}
        if len(existing) != len(existing_rows) or any(
            row.get("protocol") != PROTOCOL
            or row.get("git_commit") != self.commit
            or row.get("config_hash") != self.config_hash
            for row in existing_rows
        ):
            raise ValueError("LoCoMo results mix chains, commits, protocols, or configurations")
        pending = [
            (conversation, chain)
            for conversation in self.conversations
            for chain in self.manifest["chains"][conversation]
            if chain["chain_id"] not in existing
        ]
        if limit is not None:
            pending = pending[:limit]
        completed = 0
        failures = []
        repeated_signature = None
        repeated_count = 0
        expected_chains = sum(
            len(self.manifest["chains"][conversation])
            for conversation in self.conversations
        )
        last_success = next(reversed(existing), None)
        self._write_progress(
            status="running",
            completed=len(existing),
            failed=0,
            expected=expected_chains,
            last_successful_task=last_success,
            current_task=pending[0][1]["chain_id"] if pending else None,
            started_at=started_at,
        )
        for conversation, chain in pending:
            self._write_progress(
                status="running",
                completed=len(existing) + completed,
                failed=len(failures),
                expected=expected_chains,
                last_successful_task=last_success,
                current_task=str(chain["chain_id"]),
                started_at=started_at,
            )
            try:
                row = self._run_chain(conversation, chain)
                task_root = write_task_artifacts(
                    self.output_root,
                    task_id=str(chain["chain_id"]),
                    artifacts=self._chain_artifacts(row),
                )
                validation_path = task_root / "source" / "validation_evidence.jsonl"
                existing_validation_ids = {
                    str(value["validation_id"])
                    for value in jsonl_rows(validation_path)
                }
                for evidence in row["validation_evidence"]:
                    if str(evidence["validation_id"]) not in existing_validation_ids:
                        append_jsonl(validation_path, evidence)
                append_jsonl(path, row)
                atomic_json(
                    task_root / "status.json",
                    {"status": "complete", "chain_id": chain["chain_id"]},
                )
                completed += 1
                last_success = str(chain["chain_id"])
                repeated_signature = None
                repeated_count = 0
                expected = len(self.conversations)
                write_locomo_conditional_report(
                    output_root=self.output_root,
                    report_path=ROOT / "reports" / "live" / "LoCoMo_条件化规则进度.md",
                    expected_conversations=expected,
                )
                write_live_api_cost_report(self.commit)
                total_completed = len(existing) + completed
                if total_completed and total_completed % 5 == 0:
                    write_locomo_conditional_report(
                        output_root=self.output_root,
                        report_path=(
                            ROOT
                            / "reports"
                            / "live"
                            / "snapshots"
                            / f"locomo-{self.split}-{total_completed:03d}.md"
                        ),
                        expected_conversations=expected,
                    )
                if self.split == "main_test" and total_completed == expected_chains:
                    write_locomo_conditional_report(
                        output_root=self.output_root,
                        report_path=REPORT_PATH,
                        expected_conversations=expected,
                    )
            except Exception as error:
                signature = (type(error).__name__, str(error))
                repeated_count = (
                    repeated_count + 1 if signature == repeated_signature else 1
                )
                repeated_signature = signature
                failure = {
                    "status": "incomplete",
                    "chain_id": chain["chain_id"],
                    "conversation_id": conversation,
                    "git_commit": self.commit,
                    "config_hash": self.config_hash,
                    "error_type": type(error).__name__,
                    "error": str(error),
                    "last_successful_task": last_success,
                }
                append_jsonl(self.output_root / "failures.jsonl", failure)
                atomic_json(
                    self.output_root
                    / "tasks"
                    / safe_task_name(str(chain["chain_id"]))
                    / "status.json",
                    failure,
                )
                failures.append(failure)
                if repeated_count >= 2:
                    record_change(
                        ROOT / "reports" / "live" / "change_log.md",
                        event_type="systemic_failure",
                        commit=self.commit,
                        config_hash=self.config_hash,
                        detail=f"LoCoMo stopped after repeated {signature[0]} at {chain['chain_id']}",
                    )
                    break
        complete_count = len(existing) + completed
        self._write_progress(
            status=(
                "incomplete_failures_require_repair"
                if failures
                else "complete"
                if complete_count == expected_chains
                else "paused"
            ),
            completed=complete_count,
            failed=len(failures),
            expected=expected_chains,
            last_successful_task=last_success,
            current_task=None,
            started_at=started_at,
        )
        if failures:
            raise RuntimeError("LoCoMo conditional-rule run has isolated failures")
        if self.split == "main_test" and complete_count == expected_chains:
            write_locomo_conditional_report(
                output_root=self.output_root,
                report_path=REPORT_PATH,
                expected_conversations=len(self.conversations),
            )
        return completed


def _real_dependencies():
    _configure_siliconflow()
    from llm.controller import LLM
    from llm.embeddings import get_openai_embedding
    from transformers import AutoTokenizer

    def model_factory(task_id: str, role: str):
        return ExplicitModel(LLM(), MODEL_ID)

    def embedder(texts: Sequence[str]):
        return get_openai_embedding(list(texts), model=EMBEDDING_MODEL_ID, batch_size=96)

    tokenizer = AutoTokenizer.from_pretrained(EMBEDDING_MODEL_ID, use_fast=True)
    if not getattr(tokenizer, "is_fast", False):
        raise RuntimeError("raw-turn-chunk-v3 requires a fast BGE-M3 tokenizer")
    return model_factory, embedder, tokenizer


def _scope_output(commit: str, split: str) -> Path:
    scope = "development" if split == "development" else "main_test"
    return ROOT / "runs" / "scientific" / "locomo_conditional_rules" / commit / scope


def freeze_completed_development(commit: str, config: LoCoMoConditionalConfig) -> Path:
    root = _scope_output(commit, "development")
    rows = jsonl_rows(root / "results.jsonl")
    conversations = {row["conversation_id"] for row in rows}
    manifest = load_transfer_manifest()
    expected_chains = {
        chain["chain_id"]
        for conversation in manifest["development_conversations"]
        for chain in manifest["chains"][conversation]
    }
    if (
        conversations != {"conv-26", "conv-30"}
        or {row["chain_id"] for row in rows} != expected_chains
    ):
        raise RuntimeError("LoCoMo configuration freezes only after both development conversations complete")
    value = {
        "status": "frozen_after_complete_dev2",
        "git_commit": commit,
        "config": config.to_dict(),
        "config_hash": next(iter({row["config_hash"] for row in rows})),
    }
    path = root.parent / "frozen_configuration.json"
    if path.exists() and json.loads(path.read_text(encoding="utf-8")) != value:
        raise FileExistsError("refusing to overwrite a different frozen LoCoMo configuration")
    atomic_json(path, value)
    record_change(
        ROOT / "reports" / "live" / "change_log.md",
        event_type="configuration_frozen",
        commit=commit,
        config_hash=str(value["config_hash"]),
        detail="LoCoMo development configuration frozen after both development conversations",
    )
    return path


def run_cli(
    split: str,
    *,
    limit: int | None = None,
    allow_main_test: bool = False,
) -> int:
    if split == "main_test" and not allow_main_test:
        raise RuntimeError("LoCoMo main_test requires --allow-main-test")
    commit = git_commit(require_clean=True)
    config = LoCoMoConditionalConfig()
    if split == "main_test":
        frozen = _scope_output(commit, "development").parent / "frozen_configuration.json"
        if not frozen.is_file() or json.loads(frozen.read_text(encoding="utf-8")).get("config") != config.to_dict():
            raise RuntimeError("LoCoMo main_test requires the frozen complete dev2 configuration")
    manifest = load_transfer_manifest()
    adapter = LoCoMoAdapter(ROOT / "data" / "official" / "locomo10.json")
    tasks = {task.task_id: task for task in adapter.online_tasks()}
    labels: dict[str, Mapping[str, Any]] | None = None

    def evaluation_loader(task_id: str) -> Mapping[str, Any]:
        nonlocal labels
        if labels is None:
            labels = adapter.eval_labels()
        return labels[task_id]
    model_factory, embedder, tokenizer = _real_dependencies()
    runner = LoCoMoConditionalRuleRunner(
        split=split,
        commit=commit,
        transfer_manifest=manifest,
        tasks=tasks,
        evaluation_loader=evaluation_loader,
        output_root=_scope_output(commit, split),
        embedder=embedder,
        tokenizer=tokenizer,
        model_factory=model_factory,
        config=config,
    )
    record_change(
        ROOT / "reports" / "live" / "change_log.md",
        event_type="formal_run_commit",
        commit=commit,
        config_hash=runner.config_hash,
        detail=f"LoCoMo {split} formal entry selected",
    )
    return runner.run(limit=limit)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("development", "main_test"))
    parser.add_argument("--limit", type=int)
    parser.add_argument("--allow-main-test", action="store_true")
    parser.add_argument("--freeze-completed-development", action="store_true")
    args = parser.parse_args()
    commit = git_commit(require_clean=True)
    if args.freeze_completed_development:
        freeze_completed_development(commit, LoCoMoConditionalConfig())
        return
    if not args.split:
        parser.error("--split is required")
    run_cli(args.split, limit=args.limit, allow_main_test=args.allow_main_test)


if __name__ == "__main__":
    main()
