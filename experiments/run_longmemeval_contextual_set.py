from __future__ import annotations

import argparse
import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter
from typing import Any, Callable, Mapping, Sequence

from adapters.context.longmemeval import LongMemEvalContextAdapter
from adapters.memory.raw_turn_backend import RawTurnMemoryBackend
from experience_control.context import ContextBuilder, ContextCache, render_context
from experience_control.core.feature_flags import MethodFeatures
from experience_control.core.models import CandidatePool, MemoryBundle, OnlineTask, TaskBrief
from experience_control.evaluation import JudgeRunner, RoleTrackedMarkdownModel
from experience_control.pipeline import ContextualSelectionPipeline
from experience_control.prompts.concepts import CONCEPT_CONTRACT_VERSION
from experience_control.prompts.contracts import PROMPT_CONTRACT_VERSION
from experience_control.reader import (
    CONTEXTUAL_READER_PROMPT_VERSION,
    ContentCachedReader,
    FixedReader,
)
from experience_control.reporting.contextual_longmemeval import (
    write_longmemeval_contextual_report,
)
from experience_control.reporting.change_log import record_change
from experience_control.reporting.task_artifacts import (
    atomic_json,
    write_task_artifacts,
)
from experience_control.retrieval.embedding_cache import EmbeddingCache
from experience_control.retrieval.hybrid_retriever import (
    RETRIEVAL_POLICY,
    HybridRetriever,
)
from experience_control.retrieval.token_chunker import (
    CHUNK_OVERLAP_TOKENS,
    MAX_CHUNK_TOKENS,
    PREFER_SENTENCE_BOUNDARY,
    PREPROCESSING_VERSION,
    TokenChunker,
)
from experience_control.rules import MATCHER_VERSION, RuleMatcher, UsageRuleStore
from experience_control.selection.contextual_set_selector import (
    PROMPT_VERSION as SELECTOR_PROMPT_VERSION,
    ContextualSetSelector,
)
from experience_control.selection.contextual_set_verifier import (
    PROMPT_VERSION as VERIFIER_PROMPT_VERSION,
    ContextualSetVerifier,
)
from experience_control.selection.relation_blind_set_control import (
    PROMPT_VERSION as RELATION_BLIND_PROMPT_VERSION,
    RelationBlindSetControl,
)
from experience_control.selection.token_counter import (
    TOKEN_COUNTER_VERSION,
    fixed_token_count,
)
from experience_control.storage import CachedMarkdownModel, CandidatePoolStore
from experiments.ablation_registry import BY_ID, LONGMEMEVAL_CONDITIONS
from experiments.run_longmemeval_nested import (
    ExplicitModel,
    RoutedExplicitModel,
    NestedLongMemEvalRunner,
    _configure_siliconflow,
    _load_evaluation,
    _official_evidence_bundles,
    _reference_sources,
    _result_value,
    _selected_sources,
)
from experiments.run_longmemeval_set_selection import (
    SetSelectionExperimentConfig,
    SetSelectionLongMemEvalRunner,
)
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
    load_manifest,
    longmemeval_formal_output_root,
    scientific_input_root,
    to_online_task,
)


PROTOCOL = "longmemeval-contextual-rules-v1"
QUERY_PREPROCESSING_VERSION = "raw-turn-query-v2-normalized"
PROMPT_VERSIONS = {
    "selector": SELECTOR_PROMPT_VERSION,
    "verifier": VERIFIER_PROMPT_VERSION,
    "relation_blind": RELATION_BLIND_PROMPT_VERSION,
    "reader": CONTEXTUAL_READER_PROMPT_VERSION,
    "judge": "judge-markdown-v1",
    "prompt_contract": PROMPT_CONTRACT_VERSION,
    "concept_contract": CONCEPT_CONTRACT_VERSION,
}
CALL_EVIDENCE = {
    "relation_blind_batch": "关系盲批量评分机制比较",
    "contextual_selector": "任务环境条件化集合选择主比较",
    "set_without_context": "无结构化环境的集合选择对照",
    "contextual_verifier": "关系感知充分性验证",
    "relation_blind_verifier": "等调用关系盲控制",
    "reader": "配对任务结果与引用分析",
    "judge": "语义正确性与失败类型分析",
    "embedding": "候选召回与成本分析",
}


MrAgentBaselineLoader = Callable[[str], Mapping[str, Any]]


@dataclass(frozen=True)
class ContextualLongMemEvalConfig(SetSelectionExperimentConfig):
    max_relation_claims: int = 4
    max_matched_rules: int = 8
    max_relation_expansion_candidates: int = 4
    prompt_language: str = "en-US"
    context_adapter_version: str = LongMemEvalContextAdapter.version
    rule_matcher_version: str = MATCHER_VERSION
    token_counter_version: str = TOKEN_COUNTER_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_contextual_task(task: OnlineTask, config: ContextualLongMemEvalConfig) -> TaskBrief:
    return TaskBrief(
        task.task_id,
        "Answer the current task with the final selected experience set.",
        (),
        (),
        ("No gold answer, official evidence, question type, or Judge result is visible online.",),
        task.temporal_anchor,
        task.question,
    )


def _bundle_tokens(bundles: Sequence[MemoryBundle], locale: str) -> int:
    from experience_control.rendering.memory_card import render_memory_card

    return sum(
        fixed_token_count(render_memory_card(bundle, locale=locale))
        for bundle in bundles
    )


def _prefix_within_budget(
    candidates: Sequence[MemoryBundle], token_budget: int, locale: str
) -> tuple[MemoryBundle, ...]:
    selected: list[MemoryBundle] = []
    used = 0
    for candidate in candidates:
        tokens = _bundle_tokens((candidate,), locale)
        if used + tokens > token_budget:
            break
        selected.append(candidate)
        used += tokens
    return tuple(selected)


def _contract_trace(run) -> dict[str, object] | None:
    contract = getattr(run, "contract", None)
    if contract is None:
        return None
    return {
        "version": contract.version,
        "locale": contract.locale,
        "system_prompt": contract.system_prompt,
        "user_prompt": contract.user_prompt,
    }


def _messages_markdown(messages: Sequence[Mapping[str, str]]) -> str:
    return "\n\n".join(
        f"## {message['role'].title()}\n\n{message['content']}"
        for message in messages
    )


class _ContextBoundReader(ContentCachedReader):
    def __init__(self, *args, context, **kwargs):
        super().__init__(*args, **kwargs)
        self.context = context

    def answer(self, task, bundles, *, context=None):
        return super().answer(task, bundles, context=context or self.context)


class _LanguageBoundJudge:
    def __init__(self, judge: JudgeRunner, language: str):
        self.judge = judge
        self.language = language

    def evaluate_offline(self, **kwargs):
        return self.judge.evaluate_offline(language=self.language, **kwargs)


class ContextualLongMemEvalRunner(SetSelectionLongMemEvalRunner):
    def __init__(
        self,
        *args,
        mragent_user_only_loader: MrAgentBaselineLoader | None = None,
        mragent_full_turn_loader: MrAgentBaselineLoader | None = None,
        config: ContextualLongMemEvalConfig | None = None,
        **kwargs,
    ):
        actual_config = config or ContextualLongMemEvalConfig()
        super().__init__(*args, config=actual_config, legacy_cache_root=None, **kwargs)
        self.config = actual_config
        self.mragent_user_only_loader = mragent_user_only_loader
        self.mragent_full_turn_loader = mragent_full_turn_loader
        self.context_builder = ContextBuilder(LongMemEvalContextAdapter())
        self.context_cache = ContextCache(
            ROOT / "runs" / "scientific" / "cache" / "contexts"
        )
        self.rule_store = UsageRuleStore(self.output_root / "usage_rules")
        self._contexts: dict[str, object] = {}
        self._ranked_candidates: dict[str, tuple[MemoryBundle, ...]] = {}
        self.config_payload = {
            "protocol": PROTOCOL,
            "git_commit": self.commit,
            "manifest": (
                "manifests/longmemeval_dev_60.json"
                if self.manifest["split"] == "development"
                else "manifests/longmemeval_test_440.json"
            ),
            "manifest_hash": canonical_hash(self.manifest),
            "config": self.config.to_dict(),
            "feature_flags": {
                condition.condition_id: condition.features.to_dict()
                for condition in LONGMEMEVAL_CONDITIONS
            },
            "prompt_versions": PROMPT_VERSIONS,
            "concept_contract_version": CONCEPT_CONTRACT_VERSION,
            "prompt_contract_version": PROMPT_CONTRACT_VERSION,
            "retrieval_policy": RETRIEVAL_POLICY,
            "rule_matcher_version": MATCHER_VERSION,
            "call_evidence": CALL_EVIDENCE,
            "legacy_sequential_selector": "deprecated_not_mixed",
            "mragent_execution": {
                "upstream_user_only": (
                    "independent_frozen_baseline"
                    if self.mragent_user_only_loader is not None
                    else "parallel_run_not_loaded"
                ),
                "full": (
                    "independent_frozen_baseline"
                    if self.mragent_full_turn_loader is not None
                    else "parallel_run_not_loaded"
                ),
            },
        }
        self.config_hash = canonical_hash(self.config_payload)
        self.formal_retriever = HybridRetriever(
            candidate_k=self.config.candidate_k,
            rrf_k=self.config.rrf_k,
        )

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

    def _reader(self, task_id: str) -> ContentCachedReader:
        context = self._contexts.get(task_id)
        if context is None:
            raise RuntimeError("Reader context must be built before task execution")
        return _ContextBoundReader(
            self._model(task_id, "reader", PROMPT_VERSIONS["reader"]),
            self.output_root / "cache" / "reader_results.jsonl",
            model_id=self.config.model_id,
            temperature=self.config.temperature,
            max_retries=self.config.max_parse_retries,
            prompt_version=PROMPT_VERSIONS["reader"],
            context=context,
        )

    def _judge(self, task_id: str):
        context = self._contexts.get(task_id)
        if context is None:
            raise RuntimeError("Judge language context is unavailable")
        judge = JudgeRunner(
            self.model_factory(task_id, "judge"),
            self.output_root / "cache" / "judge_results.jsonl",
            usage_recorder=self.usage,
            temperature=self.config.temperature,
            max_parse_retries=self.config.max_parse_retries,
            judge_id="fixed-markdown-judge",
            model_id=self.config.model_id,
            usage_role="judge",
            evidence_target=CALL_EVIDENCE["judge"],
        )
        return _LanguageBoundJudge(judge, context.language)

    def _candidate_pool(
        self,
        task: OnlineTask,
        bundles: Sequence[MemoryBundle],
        *,
        persist: bool = True,
    ) -> tuple[CandidatePool, dict[str, Any], tuple[MemoryBundle, ...]]:
        os.environ["EXPERIENCE_EMBEDDING_USAGE_LOG_PATH"] = str(
            self.embedding_usage_path
        )
        os.environ["EXPERIENCE_EMBEDDING_TASK_ID"] = task.task_id
        os.environ["EXPERIENCE_EMBEDDING_EVIDENCE_TARGET"] = CALL_EVIDENCE[
            "embedding"
        ]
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
        retrieval = self.formal_retriever.retrieve(
            task_id=task.task_id,
            question=task.question,
            temporal_anchor=task.temporal_anchor,
            chunked=chunked,
            chunk_embeddings=turns.vectors,
            query_embedding=query.vectors,
        )
        self._ranked_candidates[task.task_id] = retrieval.ranked_bundles
        provenance = chunked.provenance()
        provenance_path = self.output_root / "chunk_provenance" / f"{task.task_id}.json"
        if persist:
            if provenance_path.exists():
                if json.loads(provenance_path.read_text(encoding="utf-8")) != provenance:
                    raise FileExistsError("chunk provenance differs from the frozen artifact")
            else:
                atomic_json(provenance_path, provenance)
            CandidatePoolStore().freeze(
                self.output_root / "candidate_pools" / f"{task.task_id}.json",
                retrieval.pool,
            )
        return retrieval.pool, {
            "preprocessing_version": self.config.chunker_version,
            "retrieval_policy": RETRIEVAL_POLICY,
            "turn_cache_keys": list(turns.cache_keys),
            "turn_cache_hits": list(turns.cache_hits),
            "query_cache_key": query.cache_keys[0],
            "query_cache_hit": query.cache_hit,
            "chunk_count": len(chunked.chunks),
            "parent_turn_count": len(bundles),
            "highest_chunk_ids": list(retrieval.highest_chunk_ids),
            "provenance_path": str(provenance_path.resolve()),
            "provenance_hash": canonical_hash(provenance),
        }, retrieval.prompt_bundles

    def _run_online_methods(
        self, task: OnlineTask, pool: CandidatePool, brief: TaskBrief
    ) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
        context = self._contexts[task.task_id]
        if self.rule_store.latest_rules():
            raise RuntimeError("LongMemEval requires an empty cross-task usage-rule store")
        rules = ()
        base_features = BY_ID["contextual_set"].features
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
            selector,
            verifier,
            matcher=RuleMatcher(max_matches=self.config.max_matched_rules),
            candidate_k=self.config.candidate_k,
            max_relation_expansion_candidates=self.config.max_relation_expansion_candidates,
        )
        preparation = pipeline.prepare(
            context,
            pool,
            rules,
            features=base_features,
            ranked_candidates=self._ranked_candidates[task.task_id],
            retrieval_trace={"retrieval_policy": pool.retrieval_policy},
        )
        without_context_preparation = pipeline.prepare(
            context,
            pool,
            (),
            features=BY_ID["set_without_context"].features,
            ranked_candidates=self._ranked_candidates[task.task_id],
            retrieval_trace={"retrieval_policy": pool.retrieval_policy},
        )
        without_context = ContextualSetSelector(
            self._model(
                task.task_id,
                "set_without_context",
                SELECTOR_PROMPT_VERSION,
            ),
            temperature=self.config.temperature,
            max_parse_retries=self.config.max_parse_retries,
            confidence_threshold=self.config.verification_confidence_threshold,
        ).select(
            task,
            without_context_preparation.context,
            without_context_preparation.candidate_pool,
            (),
            max_selected_memories=self.config.selected_k,
            max_selected_tokens=self.config.selected_token_limit,
            max_relation_claims=self.config.max_relation_claims,
            show_context=False,
            show_matched_rules=False,
        )
        l4 = selector.select(
            task,
            preparation.context,
            preparation.candidate_pool,
            preparation.matched_rules,
            max_selected_memories=self.config.selected_k,
            max_selected_tokens=self.config.selected_token_limit,
            max_relation_claims=self.config.max_relation_claims,
        )
        l5 = verifier.verify(
            task,
            preparation.context,
            preparation.candidate_pool,
            preparation.matched_rules,
            l4,
            max_selected_memories=self.config.selected_k,
            max_selected_tokens=self.config.selected_token_limit,
            max_relation_claims=self.config.max_relation_claims,
        )
        blind = RelationBlindSetControl(
            self._model(
                task.task_id,
                "relation_blind_verifier",
                RELATION_BLIND_PROMPT_VERSION,
            ),
            temperature=self.config.temperature,
            max_parse_retries=self.config.max_parse_retries,
        )
        l6 = blind.verify(
            task,
            preparation.context,
            preparation.candidate_pool,
            l4,
            max_selected_memories=self.config.selected_k,
            max_selected_tokens=self.config.selected_token_limit,
        )
        if l5.triggered != l6.triggered or l5.trigger_reasons != l6.trigger_reasons:
            raise RuntimeError("relation-aware and relation-blind verification must share one trigger")
        l3 = RelationBlindSetControl(
            self._model(
                task.task_id,
                "relation_blind_batch",
                RELATION_BLIND_PROMPT_VERSION,
            ),
            temperature=self.config.temperature,
            max_parse_retries=self.config.max_parse_retries,
        ).select(
            task,
            preparation.context,
            preparation.candidate_pool,
            max_selected_memories=self.config.selected_k,
            max_selected_tokens=self.config.selected_token_limit,
        )
        matched_budget = _prefix_within_budget(
            pool.candidates,
            _bundle_tokens(l4.selected_bundles, context.language),
            context.language,
        )
        mragent_results = {}
        if self.mragent_user_only_loader is not None:
            mragent_results["mragent_user_only"] = self.mragent_user_only_loader(
                task.task_id
            )
        if self.mragent_full_turn_loader is not None:
            mragent_results["mragent_full_turn"] = self.mragent_full_turn_loader(
                task.task_id
            )
        mragent_bundles = {
            condition_id: tuple(value["bundles"])
            for condition_id, value in mragent_results.items()
        }
        selected = {
            "no_history": (),
            "hybrid_top2": tuple(pool.candidates[:2]),
            "hybrid_top4": tuple(pool.candidates[: self.config.selected_k]),
            "token_matched_prefix": matched_budget,
            "relation_blind_batch": l3.selected_bundles,
            "set_without_context": without_context.selected_bundles,
            "contextual_set": l4.selected_bundles,
            "contextual_verified": l5.selected_bundles,
            "equal_call_relation_blind": l6.selected_bundles,
            **mragent_bundles,
        }
        traces = {
            "no_history": {"model_call_count": 0, "selection_policy": "no_history"},
            "hybrid_top2": {"model_call_count": 0, "selection_policy": "hybrid_top2"},
            "hybrid_top4": {"model_call_count": 0, "selection_policy": "hybrid_top4"},
            "token_matched_prefix": {
                "model_call_count": 0,
                "selection_policy": "token_matched_prefix",
                "matched_token_budget": _bundle_tokens(
                    l4.selected_bundles, context.language
                ),
            },
            "relation_blind_batch": {
                **l3.to_dict(), "prompt_contract": _contract_trace(l3)
            },
            "set_without_context": {
                **without_context.to_dict(),
                "prompt_contract": _contract_trace(without_context),
            },
            "contextual_set": {
                **l4.to_dict(), "prompt_contract": _contract_trace(l4)
            },
            "contextual_verified": {
                **l5.to_dict(),
                "prompt_contract": _contract_trace(l5),
                "base_contextual_selection": {
                    **l4.to_dict(),
                    "prompt_contract": _contract_trace(l4),
                },
            },
            "equal_call_relation_blind": {
                **l6.to_dict(),
                "prompt_contract": _contract_trace(l6),
                "base_contextual_selection": {
                    **l4.to_dict(),
                    "prompt_contract": _contract_trace(l4),
                },
            },
        }
        for condition_id, value in mragent_results.items():
            traces[condition_id] = {
                "model_call_count": 0,
                "selection_policy": f"independent_frozen_{condition_id}",
                "source_artifact": value.get("source_artifact"),
            }
        reader = self._reader(task.task_id)
        methods = {}
        for condition_id, bundles in selected.items():
            if condition_id in mragent_results:
                answer_value = dict(mragent_results[condition_id]["reader"])
            else:
                answer_value = _result_value(reader.answer(brief, bundles))
            methods[condition_id] = {
                "condition_id": condition_id,
                "display_name": BY_ID[condition_id].display_name,
                "selected_memory_ids": [bundle.memory_id for bundle in bundles],
                "selected_token_count": _bundle_tokens(bundles, context.language),
                "selection_trace": traces[condition_id],
                "reader": answer_value,
                "baseline_api_usage": (
                    list(mragent_results[condition_id].get("api_usage", ()))
                    if condition_id in mragent_results
                    else []
                ),
            }
        return methods, {
            "preparation": preparation,
            "l4": l4,
            "l5": l5,
            "l6": l6,
            "selected": selected,
            "without_context": without_context,
        }

    def _evaluate(self, task, brief, bundles, pool, methods):
        values, diagnostic = super()._evaluate(task, brief, bundles, pool, methods)
        official = values.pop("L7")
        official.update(
            {
                "condition_id": "official_evidence",
                "display_name": BY_ID["official_evidence"].display_name,
            }
        )
        official["selection_trace"].update(
            {
                "condition_id": "official_evidence",
                "display_name": BY_ID["official_evidence"].display_name,
            }
        )
        values["official_evidence"] = official
        return values, diagnostic

    def _task_artifacts(
        self,
        row: Mapping[str, Any],
        *,
        task: OnlineTask,
        brief: TaskBrief,
        context,
        preparation,
        selected: Mapping[str, Sequence[MemoryBundle]],
        all_bundles: Sequence[MemoryBundle],
        reference_answer: str,
    ) -> Mapping[str, object]:
        artifacts: dict[str, object] = {
            "context.json": context.canonical_dict(),
            "context_rendered.md": render_context(context),
            "candidate_pool.json": row["candidate_pool"],
            "candidate_pool_hash.txt": str(row["candidate_pool_hash"]),
            "retrieval_trace.json": row["embedding_cache"],
            "matched_rules.json": [
                {
                    "rule": match.rule.canonical_dict(),
                    "match_score": match.match_score,
                    "matched_conditions": [asdict(value) for value in match.matched_conditions],
                    "mismatched_conditions": [asdict(value) for value in match.mismatched_conditions],
                }
                for match in preparation.matched_rules
            ],
            "config.json": row["config"],
            "config_hash.txt": str(row["config_hash"]),
            "git_commit.txt": str(row["git_commit"]),
            "usage.json": row["api_usage"],
            "status.json": {"status": "evaluated_pending_append", "task_id": row["task_id"]},
        }
        available = {
            bundle.memory_id: bundle
            for bundle in (
                *all_bundles,
                *(bundle for values in selected.values() for bundle in values),
            )
        }
        for condition_id, method in row["methods"].items():
            prefix = f"methods/{condition_id}"
            trace = method["selection_trace"]
            artifacts[f"{prefix}/selection_result.json"] = trace
            artifacts[f"{prefix}/final_set.json"] = {
                "selected_memory_ids": method["selected_memory_ids"],
                "selected_token_count": method["selected_token_count"],
            }
            artifacts[f"{prefix}/reader_result.json"] = method["reader"]
            artifacts[f"{prefix}/judge_result.json"] = method["judge"]
            artifacts[f"{prefix}/metrics.json"] = method["metrics"]
            bundles = tuple(
                sorted(
                    (
                        available[memory_id]
                        for memory_id in method["selected_memory_ids"]
                        if memory_id in available
                    ),
                    key=lambda bundle: bundle.memory_id,
                )
            )
            artifacts[f"{prefix}/reader_prompt.md"] = _messages_markdown(
                FixedReader.render_messages(brief, bundles, context=context)
            )
            artifacts[f"{prefix}/reader_response.md"] = method["reader"][
                "raw_response"
            ]
            artifacts[f"{prefix}/judge_prompt.md"] = _messages_markdown(
                JudgeRunner.render_messages(
                    task.question,
                    reference_answer,
                    method["reader"]["answer"],
                    context.language,
                )
            )
            artifacts[f"{prefix}/judge_response.md"] = method["judge"][
                "raw_response"
            ]
            base_trace = trace.get("base_contextual_selection", {})
            base_contract = base_trace.get("prompt_contract")
            if base_contract:
                artifacts[f"{prefix}/selector_prompt.md"] = (
                    base_contract["system_prompt"]
                    + "\n\n"
                    + base_contract["user_prompt"]
                )
                base_attempts = base_trace.get("raw_attempts", ())
                if base_attempts:
                    artifacts[f"{prefix}/selector_response.md"] = base_attempts[-1]
            contract = trace.get("prompt_contract")
            if contract:
                kind = (
                    "verifier"
                    if condition_id in {
                        "contextual_verified",
                        "equal_call_relation_blind",
                    }
                    else "selector"
                )
                artifacts[f"{prefix}/{kind}_prompt.md"] = (
                    contract["system_prompt"] + "\n\n" + contract["user_prompt"]
                )
                attempts = trace.get("raw_attempts", ())
                if attempts:
                    artifacts[f"{prefix}/{kind}_response.md"] = attempts[-1]
        return artifacts

    def _run_task(self, task: OnlineTask, last_successful_task: str | None) -> dict[str, Any]:
        started = perf_counter()
        usage_before = len(self.usage.records())
        embedding_before = len(jsonl_rows(self.embedding_usage_path))
        context, context_cache_key, context_cached = self.context_cache.get_or_build(
            task, self.context_builder, language=self.config.prompt_language
        )
        self._contexts[task.task_id] = context
        bundles = RawTurnMemoryBackend().build(task)
        pool, embedding_cache, prompt_bundles = self._candidate_pool(task, bundles)
        brief = build_contextual_task(task, self.config)
        methods, online_trace = self._run_online_methods(task, pool, brief)
        # Evaluation labels remain unreachable until every online method and Reader completes.
        methods, diagnostic = self._evaluate(
            task, brief, prompt_bundles, pool, methods
        )
        reference_answer = str(dict(self.evaluation_loader(task.task_id))["answer"])
        usage_after = self.usage.records()
        embedding_after = jsonl_rows(self.embedding_usage_path)
        row = {
            "status": "complete",
            "protocol": PROTOCOL,
            "task_id": task.task_id,
            "git_commit": self.commit,
            "config_hash": self.config_hash,
            "config": self.config_payload,
            "context_hash": context.context_hash(),
            "context_cache_key": context_cache_key,
            "context_cached": context_cached,
            "candidate_pool_hash": canonical_hash(pool.to_dict()),
            "candidate_pool": pool.to_dict(),
            "embedding_cache": embedding_cache,
            "methods": methods,
            "candidate_diagnostic": diagnostic,
            "api_usage": [
                {
                    **record.to_dict(),
                    "evidence_target": CALL_EVIDENCE.get(record.role),
                }
                for record in usage_after[usage_before:]
            ] + [
                {**value, "evidence_target": CALL_EVIDENCE["embedding"]}
                for value in embedding_after[embedding_before:]
            ],
            "elapsed_seconds": perf_counter() - started,
            "previous_successful_task": last_successful_task,
        }
        write_task_artifacts(
            self.output_root,
            task_id=task.task_id,
            artifacts=self._task_artifacts(
                row,
                task=task,
                brief=brief,
                context=context,
                preparation=online_trace["preparation"],
                selected=online_trace["selected"],
                all_bundles=prompt_bundles,
                reference_answer=reference_answer,
            ),
        )
        return row

    def run(self, *, limit: int | None = None) -> int:
        started_at = perf_counter()
        results_path = self.output_root / "results.jsonl"
        existing = jsonl_rows(results_path)
        complete = {}
        for row in existing:
            if (
                row.get("protocol") != PROTOCOL
                or row.get("git_commit") != self.commit
                or row.get("config_hash") != self.config_hash
            ):
                raise ValueError("result file mixes protocols, commits, or configurations")
            task_id = str(row["task_id"])
            if task_id in complete:
                raise ValueError(f"duplicate completed result for {task_id}")
            complete[task_id] = row
        pending = [task for task in self.online_tasks if task.task_id not in complete]
        if limit is not None:
            pending = pending[:limit]
        last_success = next(reversed(complete), None)
        failures = []
        repeated_signature = None
        repeated_count = 0
        completed_now = 0
        self._write_progress(
            status="running",
            completed=len(complete),
            failed=0,
            last_successful_task=last_success,
            current_task=pending[0].task_id if pending else None,
            started_at=started_at,
        )
        for task in pending:
            try:
                row = self._run_task(task, last_success)
                append_jsonl(results_path, row)
                completed_now += 1
                last_success = task.task_id
                repeated_signature = None
                repeated_count = 0
                atomic_json(
                    self.output_root / "tasks" / task.task_id / "status.json",
                    {"status": "complete", "task_id": task.task_id},
                )
                self._write_reports()
                self._write_progress(
                    status="running",
                    completed=len(complete) + completed_now,
                    failed=len(failures),
                    last_successful_task=last_success,
                    current_task=None,
                    started_at=started_at,
                )
            except Exception as error:
                signature = (type(error).__name__, str(error))
                repeated_count = repeated_count + 1 if signature == repeated_signature else 1
                repeated_signature = signature
                failure = {
                    "status": "incomplete",
                    "task_id": task.task_id,
                    "git_commit": self.commit,
                    "config_hash": self.config_hash,
                    "error_type": signature[0],
                    "error": signature[1],
                    "last_successful_task": last_success,
                }
                append_jsonl(self.output_root / "failures.jsonl", failure)
                atomic_json(
                    self.output_root / "tasks" / task.task_id / "status.json",
                    failure,
                )
                failures.append((task.task_id, *signature))
                if repeated_count >= 2:
                    record_change(
                        self.output_root / "change_log.md",
                        event_type="systemic_failure",
                        commit=self.commit,
                        config_hash=self.config_hash,
                        detail=f"LongMemEval stopped after repeated {signature[0]} at {task.task_id}",
                    )
                    break
        complete_count = len(complete) + completed_now
        final_status = (
            "incomplete_failures_require_repair"
            if failures else
            "complete" if complete_count == len(self.online_tasks) else "paused"
        )
        self._write_progress(
            status=final_status,
            completed=complete_count,
            failed=len(failures),
            last_successful_task=last_success,
            current_task=None,
            started_at=started_at,
        )
        if complete_count:
            self._write_reports()
        if failures:
            raise RuntimeError(
                "contextual LongMemEval pass has isolated failures: "
                + "; ".join(f"{task}={kind}: {message}" for task, kind, message in failures)
            )
        return completed_now

    def _write_reports(self) -> None:
        split = str(self.manifest["split"])
        expected = len(self.online_tasks)
        roots = ((split, self.output_root, expected),)
        completed = len(jsonl_rows(self.output_root / "results.jsonl"))
        live_name = (
            "LongMemEval_开发集进度.md"
            if split == "development" else "LongMemEval_主测试进度.md"
        )
        if completed == expected or (completed and completed % 5 == 0):
            write_longmemeval_contextual_report(
                output_roots=roots,
                report_path=ROOT / "reports" / "live" / live_name,
            )
            write_live_api_cost_report(self.commit)
        if completed and completed % 10 == 0:
            snapshot = ROOT / "reports" / "live" / "snapshots" / f"{split}-{completed:03d}.md"
            write_longmemeval_contextual_report(output_roots=roots, report_path=snapshot)
        if split == "development" and completed == expected:
            write_longmemeval_contextual_report(
                output_roots=roots,
                report_path=(
                    ROOT / "reports" / "LongMemEval_完整集合选择开发实验.md"
                ),
            )
        if split == "main_test" and completed == expected:
            development_root = longmemeval_formal_output_root(self.commit, "dev60")
            write_longmemeval_contextual_report(
                output_roots=(
                    ("development", development_root, 60),
                    (split, self.output_root, expected),
                ),
                report_path=(
                    ROOT
                    / "reports"
                    / "LongMemEval_任务环境条件化经验集合选择_正式结果.md"
                ),
            )


def load_mragent_baseline(
    path: Path,
    expected_task_ids: Sequence[str],
    *,
    expected_turn_policy: str,
) -> MrAgentBaselineLoader:
    value = json.loads(path.read_text(encoding="utf-8"))
    if (
        value.get("status") != "frozen"
        or value.get("execution") != "independent_mragent"
        or value.get("turn_policy") != expected_turn_policy
    ):
        raise ValueError("MRAgent baseline artifact is not a frozen independent run")
    tasks = value.get("tasks", {})
    if set(tasks) != set(expected_task_ids):
        raise ValueError("MRAgent baseline does not exactly cover the frozen manifest")
    values_by_task = {}
    for task_id in expected_task_ids:
        task_value = tasks[task_id]
        reader = task_value.get("reader")
        if not isinstance(reader, dict) or not isinstance(reader.get("answer"), str):
            raise ValueError("MRAgent baseline task is missing its independent answer")
        values_by_task[task_id] = {
            "bundles": tuple(
                MemoryBundle.from_dict(item) for item in task_value.get("bundles", ())
            ),
            "reader": dict(reader),
            "source_artifact": str(path.resolve()),
            "api_usage": list(task_value.get("api_usage", ())),
        }

    def load(task_id: str) -> Mapping[str, Any]:
        return values_by_task[task_id]

    return load


def _real_dependencies():
    router = _configure_siliconflow()
    from llm.controller import LLM
    from llm.embeddings import get_openai_embedding
    from llm.siliconflow_key_router import is_balance_exhaustion_error
    from transformers import AutoTokenizer

    def model_factory(task_id: str, role: str):
        return RoutedExplicitModel(router, lambda key: LLM(api_key=key), MODEL_ID)

    def embedder(texts: Sequence[str]):
        while True:
            try:
                return get_openai_embedding(
                    list(texts),
                    model=EMBEDDING_MODEL_ID,
                    api_key=router.current_key,
                    batch_size=96,
                )
            except Exception as error:
                if not is_balance_exhaustion_error(error):
                    raise
                router.rotate_key()

    tokenizer = AutoTokenizer.from_pretrained(EMBEDDING_MODEL_ID, use_fast=True)
    if not getattr(tokenizer, "is_fast", False):
        raise RuntimeError("raw-turn-chunk-v3 requires a fast BGE-M3 tokenizer")
    return model_factory, embedder, tokenizer


def _ensure_inputs(split: str, root: Path) -> None:
    required = (root / "online.json", root / "evaluation.json", root / "metadata.json")
    if all(path.is_file() for path in required):
        return
    import subprocess

    subprocess.run(
        [
            str(ROOT / ".venv" / "Scripts" / "python.exe"),
            "-m",
            "experiments.prepare_longmemeval_scientific_inputs",
            "--split",
            split,
        ],
        cwd=ROOT,
        check=True,
    )


def freeze_completed_development(commit: str, config: ContextualLongMemEvalConfig) -> Path:
    root = longmemeval_formal_output_root(commit, "dev60")
    rows = jsonl_rows(root / "results.jsonl")
    if len(rows) != 60 or len({row.get("task_id") for row in rows}) != 60:
        raise RuntimeError("development configuration can freeze only after 60 unique complete tasks")
    hashes = {row.get("config_hash") for row in rows}
    if len(hashes) != 1 or any(
        row.get("protocol") != PROTOCOL or row.get("git_commit") != commit
        for row in rows
    ):
        raise ValueError("development rows mix configurations or protocols")
    value = {
        "status": "frozen_after_complete_dev60",
        "git_commit": commit,
        "config_hash": next(iter(hashes)),
        "config": config.to_dict(),
        "prompt_versions": PROMPT_VERSIONS,
        "candidate_k": config.candidate_k,
        "selected_k": config.selected_k,
        "selected_token_limit": config.selected_token_limit,
        "verification_confidence_threshold": config.verification_confidence_threshold,
        "model_id": config.model_id,
        "temperature": config.temperature,
    }
    path = root.parent / "frozen_configuration.json"
    if path.exists() and json.loads(path.read_text(encoding="utf-8")) != value:
        raise FileExistsError("refusing to overwrite a different frozen configuration")
    atomic_json(path, value)
    record_change(
        root / "change_log.md",
        event_type="configuration_frozen",
        commit=commit,
        config_hash=str(value["config_hash"]),
        detail="LongMemEval development configuration frozen after 60 complete tasks",
    )
    return path


def _require_main_configuration(commit: str, config: ContextualLongMemEvalConfig) -> None:
    path = longmemeval_formal_output_root(commit, "dev60").parent / "frozen_configuration.json"
    if not path.is_file():
        raise RuntimeError("main_test requires a frozen complete dev60 configuration")
    value = json.loads(path.read_text(encoding="utf-8"))
    if (
        value.get("status") != "frozen_after_complete_dev60"
        or value.get("git_commit") != commit
        or value.get("config") != config.to_dict()
    ):
        raise ValueError("main_test configuration differs from the frozen dev60 configuration")


def run_cli(
    split: str,
    *,
    mragent_user_only_path: Path | None = None,
    mragent_full_turn_path: Path | None = None,
    limit: int | None = None,
    allow_main_test: bool = False,
) -> int:
    if split == "main_test" and not allow_main_test:
        raise RuntimeError("main_test requires the explicit --allow-main-test flag")
    manifest, _, output_name = load_manifest(split)
    commit = git_commit(require_clean=True)
    config = ContextualLongMemEvalConfig()
    if split == "main_test":
        _require_main_configuration(commit, config)
    input_root = scientific_input_root(manifest, split)
    _ensure_inputs(split, input_root)
    online_values = json.loads((input_root / "online.json").read_text(encoding="utf-8"))
    assert_online_only(online_values)
    by_id = {value["task_id"]: value for value in online_values}
    ordered = [to_online_task(by_id[task_id]) for task_id in manifest["ids"]]
    if (mragent_user_only_path is None) != (mragent_full_turn_path is None):
        raise ValueError("both MRAgent baseline paths must be provided together")
    user_only_baseline = (
        load_mragent_baseline(
            mragent_user_only_path,
            manifest["ids"],
            expected_turn_policy="upstream_user_only",
        )
        if mragent_user_only_path is not None
        else None
    )
    full_turn_baseline = (
        load_mragent_baseline(
            mragent_full_turn_path,
            manifest["ids"],
            expected_turn_policy="full",
        )
        if mragent_full_turn_path is not None
        else None
    )
    model_factory, embedder, tokenizer = _real_dependencies()
    runner = ContextualLongMemEvalRunner(
        manifest=manifest,
        commit=commit,
        output_root=longmemeval_formal_output_root(commit, output_name),
        online_tasks=ordered,
        evaluation_loader=_load_evaluation(input_root / "evaluation.json"),
        embedder=embedder,
        tokenizer=tokenizer,
        model_factory=model_factory,
        config=config,
        mragent_user_only_loader=user_only_baseline,
        mragent_full_turn_loader=full_turn_baseline,
        report_path=None,
    )
    record_change(
        runner.output_root / "change_log.md",
        event_type="formal_run_commit",
        commit=commit,
        config_hash=runner.config_hash,
        detail=f"LongMemEval {split} formal entry selected",
    )
    return runner.run(limit=limit)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("development", "main_test"))
    parser.add_argument("--mragent-user-only", type=Path)
    parser.add_argument("--mragent-full-turn", type=Path)
    parser.add_argument("--without-mragent-baselines", action="store_true")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--allow-main-test", action="store_true")
    parser.add_argument("--freeze-completed-development", action="store_true")
    args = parser.parse_args()
    commit = git_commit(require_clean=True)
    if args.freeze_completed_development:
        freeze_completed_development(commit, ContextualLongMemEvalConfig())
        return
    if not args.split:
        parser.error("--split is required")
    if args.without_mragent_baselines and (
        args.mragent_user_only is not None or args.mragent_full_turn is not None
    ):
        parser.error("baseline paths cannot be combined with --without-mragent-baselines")
    if not args.without_mragent_baselines and (
        args.mragent_user_only is None or args.mragent_full_turn is None
    ):
        parser.error(
            "provide both MRAgent baseline paths or use --without-mragent-baselines"
        )
    run_cli(
        args.split,
        mragent_user_only_path=args.mragent_user_only,
        mragent_full_turn_path=args.mragent_full_turn,
        limit=args.limit,
        allow_main_test=args.allow_main_test,
    )


if __name__ == "__main__":
    main()
