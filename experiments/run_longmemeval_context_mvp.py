from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from time import perf_counter
from typing import Any, Callable, Mapping, Sequence

from adapters.context.longmemeval import LongMemEvalContextAdapter
from adapters.memory.raw_turn_backend import RawTurnMemoryBackend
from experience_control.context import ContextBuilder, render_context
from experience_control.core.feature_flags import MethodFeatures
from experience_control.core.models import CandidatePool, MemoryBundle, OnlineTask, TaskBrief
from experience_control.evaluation import (
    JudgeRunner,
    RoleTrackedMarkdownModel,
    UsageRecorder,
    compute_task_metrics,
)
from experience_control.reader import ContentCachedReader, FixedReader
from experience_control.rendering.memory_card import render_memory_card
from experience_control.reporting.change_log import record_change
from experience_control.reporting.context_mvp import write_context_mvp_report
from experience_control.reporting.task_artifacts import atomic_json, atomic_text, safe_task_name
from experience_control.retrieval.embedding_cache import EmbeddingCache
from experience_control.retrieval.hybrid_retriever import RETRIEVAL_POLICY, HybridRetriever
from experience_control.retrieval.token_chunker import (
    CHUNK_OVERLAP_TOKENS,
    MAX_CHUNK_TOKENS,
    PREPROCESSING_VERSION,
    TokenChunker,
)
from experience_control.selection.common import MarkdownParseFailure
from experience_control.selection.context_mvp_selector import (
    PROMPT_VERSION as SELECTOR_PROMPT_VERSION,
    ContextMvpSelectionRun,
    ContextMvpSetSelector,
)
from experience_control.selection.token_counter import fixed_token_count
from experience_control.storage import CachedMarkdownModel, CandidatePoolStore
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
    scientific_input_root,
    to_online_task,
)


PROTOCOL_VERSION = "longmemeval-context-mvp-v1"
MANIFEST_PATH = ROOT / "manifests" / "longmemeval_context_mvp_12.json"
DEV_MANIFEST_PATH = ROOT / "manifests" / "longmemeval_dev_60.json"
LIVE_REPORT_PATH = ROOT / "reports" / "live" / "LongMemEval_Context_MVP_进度.md"
FINAL_REPORT_PATH = ROOT / "reports" / "LongMemEval_任务环境条件化集合选择_MVP.md"
QUERY_PREPROCESSING_VERSION = "raw-turn-query-v2-normalized"
READER_PROMPT_VERSION = "longmemeval-context-mvp-fixed-reader-v1"
JUDGE_PROMPT_VERSION = "judge-markdown-v1"
CHAT_INPUT_CNY_PER_MILLION = 0.50
CHAT_OUTPUT_CNY_PER_MILLION = 1.00
PRICING_SOURCE = "https://siliconflow.cn/pricing"

METHODS = (
    "no_history",
    "hybrid_top4",
    "set_without_context",
    "set_with_context",
)

WITH_CONTEXT_FEATURES = MethodFeatures(
    use_context_state=True,
    use_temporal_anchor=True,
    use_usage_rules=False,
    use_rule_conditions=False,
    expose_relation_claims=False,
    use_set_verifier=False,
    allow_relation_expansion=False,
    require_validated_rules=False,
    persist_rules=False,
    enforce_minimal_set=True,
    permute_candidate_order=False,
    locale="en-US",
)
WITHOUT_CONTEXT_FEATURES = MethodFeatures(
    use_context_state=False,
    use_temporal_anchor=False,
    use_usage_rules=False,
    use_rule_conditions=False,
    expose_relation_claims=False,
    use_set_verifier=False,
    allow_relation_expansion=False,
    require_validated_rules=False,
    persist_rules=False,
    enforce_minimal_set=True,
    permute_candidate_order=False,
    locale="en-US",
)


class ChatCallLimitReached(RuntimeError):
    pass


@dataclass(frozen=True)
class ContextMvpConfig:
    candidate_k: int = 12
    selected_k: int = 4
    selected_token_limit: int = 2048
    rrf_k: int = 60
    max_parse_retries: int = 2
    chat_call_limit: int = 140
    model_id: str = MODEL_ID
    embedding_model_id: str = EMBEDDING_MODEL_ID
    temperature: float = TEMPERATURE
    locale: str = "en-US"
    chunker_version: str = PREPROCESSING_VERSION
    max_chunk_tokens: int = MAX_CHUNK_TOKENS
    chunk_overlap_tokens: int = CHUNK_OVERLAP_TOKENS
    query_preprocessing_version: str = QUERY_PREPROCESSING_VERSION

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


class ChatBudget:
    def __init__(self, recorder: UsageRecorder, limit: int):
        self.recorder = recorder
        self.limit = limit

    @property
    def used(self) -> int:
        return sum(record.request_count for record in self.recorder.records())

    def require_one(self) -> None:
        if self.used >= self.limit:
            raise ChatCallLimitReached(
                f"chat API hard limit reached: {self.used}/{self.limit}"
            )


class PricedBudgetedMarkdownModel:
    def __init__(self, model, budget: ChatBudget):
        self.model = model
        self.budget = budget

    def chat_markdown(self, messages, *, temperature):
        self.budget.require_one()
        return self.model.chat_markdown(messages, temperature=temperature)

    def consume_markdown_usage(self):
        consume = getattr(self.model, "consume_markdown_usage", None)
        usage = consume() if callable(consume) else None
        if not usage:
            return usage
        value = dict(usage)
        if (
            value.get("cost_cny") is None
            and value.get("prompt_tokens") is not None
            and value.get("completion_tokens") is not None
        ):
            value["cost_cny"] = (
                float(value["prompt_tokens"]) * CHAT_INPUT_CNY_PER_MILLION
                + float(value["completion_tokens"]) * CHAT_OUTPUT_CNY_PER_MILLION
            ) / 1_000_000
        return value


class ExplicitMarkdownModel:
    def __init__(self, llm, model_id: str):
        self.llm = llm
        self.model_id = model_id

    def chat_markdown(self, messages, *, temperature):
        return self.llm.chat_markdown(
            messages, temperature=temperature, model=self.model_id
        )

    def consume_markdown_usage(self):
        return self.llm.consume_markdown_usage()


def output_root_for(commit: str) -> Path:
    return ROOT / "runs" / "scientific" / "context_mvp" / commit / "dev12"


def build_task_brief(task: OnlineTask) -> TaskBrief:
    return TaskBrief(
        task_id=task.task_id,
        objective="Answer the current question using only the final experience set.",
        known_information=(),
        unresolved_requirements=(),
        exclusions=(
            "Gold answers, official evidence, official question types, and Judge results are unavailable online.",
        ),
        temporal_anchor=None,
        raw_question=task.question,
    )


def _selected_sources(
    bundles: Sequence[MemoryBundle],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    sessions = tuple(
        dict.fromkeys(source for bundle in bundles for source in bundle.source_session_ids)
    )
    turns = tuple(
        dict.fromkeys(source for bundle in bundles for source in bundle.source_turn_ids)
    )
    return sessions, turns


def _reference_sources(
    task: OnlineTask, label: Mapping[str, Any]
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    official_to_local = {
        str(session.get("session_id")): f"D{int(session['session_index'])}"
        for session in task.sessions
    }
    sessions: list[str] = []
    for official in label.get("answer_session_ids", ()):
        local = official_to_local.get(str(official))
        if local:
            sessions.append(local)
    turns: list[str] = []
    for evidence in label.get("turn_evidence", ()):
        local = official_to_local.get(str(evidence["session_id"]))
        if local:
            sessions.append(local)
            turns.append(f"{local}:{int(evidence['turn_index'])}")
    return tuple(dict.fromkeys(sessions)), tuple(dict.fromkeys(turns))


def _bundle_tokens(bundles: Sequence[MemoryBundle]) -> int:
    return sum(
        fixed_token_count(
            render_memory_card(
                bundle, locale="en-US", include_usage_metadata=False
            )
        )
        for bundle in bundles
    )


def _reader_value(value) -> dict[str, object]:
    return {
        "answer": value.result.answer,
        "cited_memory_ids": list(value.result.cited_memory_ids),
        "rationale": value.result.rationale,
        "raw_response": value.result.raw_response,
        "cache_key": value.cache_key,
        "cached": value.cached,
    }


def _messages_markdown(messages: Sequence[Mapping[str, str]]) -> str:
    return "\n\n".join(
        f"## {message['role'].title()}\n\n{message['content']}" for message in messages
    )


def load_context_mvp_manifest() -> dict[str, Any]:
    value = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    boundary = value.get("freeze_boundary", {})
    if (
        value.get("dataset") != "LongMemEval"
        or value.get("split") != "development_context_mvp"
        or value.get("status") != "frozen"
        or value.get("count") != 12
        or len(value.get("ids", ())) != 12
        or boundary.get("development_only") is not True
        or boundary.get("question_type_offline_only") is not True
    ):
        raise ValueError("invalid frozen LongMemEval Context MVP manifest")
    dev = json.loads(DEV_MANIFEST_PATH.read_text(encoding="utf-8"))
    if not set(value["ids"]).issubset(dev["ids"]):
        raise ValueError("Context MVP manifest is not a subset of frozen dev60")
    source_path = ROOT / str(value["source"]["path"])
    source_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
    if source_hash != value["source"]["sha256"]:
        raise ValueError("official LongMemEval source differs from the frozen manifest")
    records = json.loads(source_path.read_text(encoding="utf-8"))
    by_id = {str(record["question_id"]): record for record in records}
    counts = {
        question_type: sum(
            by_id[task_id]["question_type"] == question_type for task_id in value["ids"]
        )
        for question_type in ("knowledge-update", "temporal-reasoning", "multi-session")
    }
    if counts != value["selection"]["question_type_quotas"]:
        raise ValueError("Context MVP manifest does not preserve the frozen 4/4/4 strata")
    return value


class ContextMvpRunner:
    def __init__(
        self,
        *,
        manifest: Mapping[str, Any],
        commit: str,
        output_root: Path,
        online_tasks: Sequence[OnlineTask],
        evaluation_loader: Callable[[str], Mapping[str, Any]],
        embedder,
        tokenizer,
        model_factory,
        config: ContextMvpConfig | None = None,
        protocol_version: str = PROTOCOL_VERSION,
        manifest_path: Path = MANIFEST_PATH,
        stage_label: str = "LongMemEval Context MVP dev12",
        live_report_path: Path = LIVE_REPORT_PATH,
        final_report_path: Path = FINAL_REPORT_PATH,
        report_title: str = "LongMemEval 任务—环境信息辅助经验集合选择 MVP",
        snapshot_prefix: str = "context-mvp",
        snapshot_counts: Sequence[int] = (6, 12),
    ):
        self.manifest = dict(manifest)
        self.commit = commit
        self.output_root = Path(output_root)
        self.online_tasks = tuple(online_tasks)
        self.evaluation_loader = evaluation_loader
        self.embedder = embedder
        self.tokenizer = tokenizer
        self.model_factory = model_factory
        self.config = config or ContextMvpConfig()
        self.protocol_version = protocol_version
        self.manifest_path = Path(manifest_path)
        self.stage_label = stage_label
        self.live_report_path = Path(live_report_path)
        self.final_report_path = Path(final_report_path)
        self.report_title = report_title
        self.snapshot_prefix = snapshot_prefix
        self.snapshot_counts = frozenset(snapshot_counts)
        if [task.task_id for task in self.online_tasks] != list(self.manifest["ids"]):
            raise ValueError("online tasks must exactly match the frozen manifest order")
        for task in self.online_tasks:
            assert_online_only(asdict(task))
        self.context_builder = ContextBuilder(LongMemEvalContextAdapter())
        self.usage = UsageRecorder(self.output_root / "usage.jsonl")
        self.chat_budget = ChatBudget(self.usage, self.config.chat_call_limit)
        self.embedding_usage_path = self.output_root / "embedding_usage.jsonl"
        self.embedding_cache = EmbeddingCache(
            ROOT / "runs" / "scientific" / "cache" / "embeddings"
        )
        self.retriever = HybridRetriever(
            candidate_k=self.config.candidate_k, rrf_k=self.config.rrf_k
        )
        self.config_payload = {
            "protocol_version": self.protocol_version,
            "git_commit": self.commit,
            "manifest": self.manifest_path.relative_to(ROOT).as_posix(),
            "manifest_hash": canonical_hash(self.manifest),
            "config": self.config.to_dict(),
            "method_features": {
                "set_without_context": WITHOUT_CONTEXT_FEATURES.to_dict(),
                "set_with_context": WITH_CONTEXT_FEATURES.to_dict(),
            },
            "prompt_versions": {
                "selector": SELECTOR_PROMPT_VERSION,
                "reader": READER_PROMPT_VERSION,
                "judge": JUDGE_PROMPT_VERSION,
            },
            "retrieval_policy": RETRIEVAL_POLICY,
            "chat_pricing": {
                "input_cny_per_million_tokens": CHAT_INPUT_CNY_PER_MILLION,
                "output_cny_per_million_tokens": CHAT_OUTPUT_CNY_PER_MILLION,
                "source": PRICING_SOURCE,
                "basis": "standard-token upper-bound estimate; provider cache discounts are not reconstructed",
            },
            "legacy_sequential_selector": "deprecated_not_loaded_or_mixed",
        }
        self.config_hash = canonical_hash(self.config_payload)
        self._write_run_metadata()

    def _write_run_metadata(self) -> None:
        self.output_root.mkdir(parents=True, exist_ok=True)
        config_path = self.output_root / "config.json"
        if config_path.is_file() and json.loads(config_path.read_text(encoding="utf-8")) != self.config_payload:
            raise ValueError("run directory already contains a different configuration")
        atomic_json(config_path, self.config_payload)
        atomic_text(self.output_root / "git_commit.txt", self.commit)
        atomic_text(self.output_root / "protocol_version.txt", self.protocol_version)
        atomic_json(
            self.output_root / "prompt_versions.json",
            self.config_payload["prompt_versions"],
        )

    def _assert_commit(self) -> None:
        current = git_commit(require_clean=True)
        if current != self.commit or self.output_root.parent.name != self.commit:
            raise RuntimeError("current code commit differs from the Context MVP run directory")

    def _provider_model(self, task_id: str, role: str):
        return PricedBudgetedMarkdownModel(
            self.model_factory(task_id, role), self.chat_budget
        )

    def _cached_model(self, task_id: str, role: str, prompt_version: str):
        tracked = RoleTrackedMarkdownModel(
            self._provider_model(task_id, role),
            task_id=task_id,
            role=role,
            usage_recorder=self.usage,
            evidence_target="LongMemEval Context MVP",
        )
        return CachedMarkdownModel(
            tracked,
            self.output_root / "raw_trace.jsonl",
            model_id=self.config.model_id,
            prompt_version=prompt_version,
        )

    def _candidate_pool(
        self, task: OnlineTask, bundles: Sequence[MemoryBundle], task_root: Path
    ) -> tuple[CandidatePool, dict[str, Any]]:
        os.environ["EXPERIENCE_EMBEDDING_USAGE_LOG_PATH"] = str(
            self.embedding_usage_path
        )
        os.environ["EXPERIENCE_EMBEDDING_TASK_ID"] = task.task_id
        os.environ["EXPERIENCE_EMBEDDING_EVIDENCE_TARGET"] = "Context MVP candidate recall"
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
        CandidatePoolStore().freeze(task_root / "candidate_pool.json", retrieval.pool)
        trace = {
            "retrieval_policy": RETRIEVAL_POLICY,
            "preprocessing_version": self.config.chunker_version,
            "turn_cache_keys": list(turns.cache_keys),
            "turn_cache_hits": list(turns.cache_hits),
            "query_cache_key": query.cache_keys[0],
            "query_cache_hit": query.cache_hit,
            "chunk_count": len(chunked.chunks),
            "parent_turn_count": len(bundles),
            "highest_chunk_ids": list(retrieval.highest_chunk_ids),
            "provenance": chunked.provenance(),
        }
        atomic_json(task_root / "retrieval_trace.json", trace)
        return retrieval.pool, trace

    def _reader(
        self,
        task: OnlineTask,
        brief: TaskBrief,
        method: str,
        bundles: Sequence[MemoryBundle],
    ) -> dict[str, object]:
        reader = ContentCachedReader(
            self._cached_model(
                task.task_id, f"reader:{method}", READER_PROMPT_VERSION
            ),
            self.output_root / "cache" / "reader_results.jsonl",
            model_id=self.config.model_id,
            temperature=self.config.temperature,
            max_retries=self.config.max_parse_retries,
            prompt_version=READER_PROMPT_VERSION,
            locale="en-US",
            include_usage_metadata=False,
        )
        return _reader_value(reader.answer(brief, bundles))

    def _judge(
        self,
        task: OnlineTask,
        method: str,
        reference_answer: str,
        predicted_answer: str,
    ):
        judge = JudgeRunner(
            self._provider_model(task.task_id, f"judge:{method}"),
            self.output_root / "cache" / "judge_results.jsonl",
            usage_recorder=self.usage,
            temperature=self.config.temperature,
            max_parse_retries=self.config.max_parse_retries,
            judge_id="fixed-markdown-judge",
            model_id=self.config.model_id,
            usage_role=f"judge:{method}",
            evidence_target="LongMemEval Context MVP offline evaluation",
        )
        return judge.evaluate_offline(
            task_id=f"{task.task_id}:{method}",
            question=task.question,
            reference_answer=reference_answer,
            predicted_answer=predicted_answer,
            language="en-US",
        )

    def _online_methods(
        self,
        task: OnlineTask,
        brief: TaskBrief,
        context,
        pool: CandidatePool,
    ) -> tuple[dict[str, dict[str, Any]], dict[str, ContextMvpSelectionRun]]:
        without = ContextMvpSetSelector(
            self._cached_model(
                task.task_id, "selector:set_without_context", SELECTOR_PROMPT_VERSION
            ),
            temperature=self.config.temperature,
            max_parse_retries=self.config.max_parse_retries,
        ).select(
            task,
            pool,
            context=None,
            locale="en-US",
            max_selected_memories=self.config.selected_k,
            max_selected_tokens=self.config.selected_token_limit,
        )
        with_context = ContextMvpSetSelector(
            self._cached_model(
                task.task_id, "selector:set_with_context", SELECTOR_PROMPT_VERSION
            ),
            temperature=self.config.temperature,
            max_parse_retries=self.config.max_parse_retries,
        ).select(
            task,
            pool,
            context=context,
            locale="en-US",
            max_selected_memories=self.config.selected_k,
            max_selected_tokens=self.config.selected_token_limit,
        )
        selected = {
            "no_history": (),
            "hybrid_top4": tuple(pool.candidates[:4]),
            "set_without_context": without.selected_bundles,
            "set_with_context": with_context.selected_bundles,
        }
        methods: dict[str, dict[str, Any]] = {}
        for method in METHODS:
            bundles = selected[method]
            methods[method] = {
                "selected_memory_ids": [bundle.memory_id for bundle in bundles],
                "selected_token_count": _bundle_tokens(bundles),
                "reader": self._reader(task, brief, method, bundles),
            }
        methods["no_history"]["selection"] = {
            "model_call_count": 0,
            "policy": "empty_experience_set",
        }
        methods["hybrid_top4"]["selection"] = {
            "model_call_count": 0,
            "policy": "frozen_hybrid_top4",
        }
        methods["set_without_context"]["selection"] = without.to_dict()
        methods["set_with_context"]["selection"] = with_context.to_dict()
        return methods, {
            "set_without_context": without,
            "set_with_context": with_context,
        }

    def _evaluate(
        self,
        task: OnlineTask,
        pool: CandidatePool,
        methods: dict[str, dict[str, Any]],
    ) -> tuple[dict[str, Any], str]:
        label = dict(self.evaluation_loader(task.task_id))
        required = {"answer", "answer_session_ids", "question_type", "turn_evidence"}
        if not required.issubset(label):
            raise ValueError("evaluation label is missing required official fields")
        reference_answer = str(label["answer"])
        reference_sessions, reference_turns = _reference_sources(task, label)
        by_id = {bundle.memory_id: bundle for bundle in pool.candidates}
        for method in METHODS:
            value = methods[method]
            selected = tuple(
                by_id[memory_id]
                for memory_id in value["selected_memory_ids"]
                if memory_id in by_id
            )
            predicted_sessions, predicted_turns = _selected_sources(selected)
            judged = self._judge(
                task, method, reference_answer, str(value["reader"]["answer"])
            )
            metrics = compute_task_metrics(
                task_id=f"{task.task_id}:{method}",
                predicted_answer=str(value["reader"]["answer"]),
                reference_answer=reference_answer,
                judge_result=judged,
                predicted_session_ids=predicted_sessions,
                reference_session_ids=reference_sessions,
                predicted_turn_ids=predicted_turns,
                reference_turn_ids=reference_turns,
            )
            value["judge"] = asdict(judged)
            value["metrics"] = asdict(metrics)
        candidate_sessions, candidate_turns = _selected_sources(pool.candidates)
        reference_target = set(reference_turns or reference_sessions)
        candidate_values = set(
            candidate_turns if reference_turns else candidate_sessions
        )
        overlap = reference_target.intersection(candidate_values)
        return (
            {
                "question_type": label["question_type"],
                "reference_session_ids": list(reference_sessions),
                "reference_turn_ids": list(reference_turns),
                "candidate_hit_at_12": (
                    None if not reference_target else bool(overlap)
                ),
                "candidate_evidence_recall": (
                    None
                    if not reference_target
                    else len(overlap) / len(reference_target)
                ),
            },
            reference_answer,
        )

    def _method_artifacts(
        self,
        task: OnlineTask,
        brief: TaskBrief,
        pool: CandidatePool,
        methods: Mapping[str, Mapping[str, Any]],
        selections: Mapping[str, ContextMvpSelectionRun],
        reference_answer: str,
    ) -> dict[str, object]:
        artifacts: dict[str, object] = {}
        by_id = {bundle.memory_id: bundle for bundle in pool.candidates}
        for method in METHODS:
            value = methods[method]
            prefix = f"methods/{method}"
            ordered = tuple(
                sorted(
                    (
                        by_id[memory_id]
                        for memory_id in value["selected_memory_ids"]
                        if memory_id in by_id
                    ),
                    key=lambda bundle: bundle.memory_id,
                )
            )
            if method != "no_history":
                artifacts[f"{prefix}/final_set.json"] = {
                    "selected_memory_ids": value["selected_memory_ids"],
                    "selected_token_count": value["selected_token_count"],
                }
            if method in selections:
                selection = selections[method]
                artifacts[f"{prefix}/selector_prompt.md"] = (
                    selection.prompt.system_prompt
                    + "\n\n"
                    + selection.prompt.user_prompt
                )
                artifacts[f"{prefix}/selector_response.md"] = selection.raw_attempts[-1]
                artifacts[f"{prefix}/selection_result.json"] = selection.to_dict()
            reader_messages = FixedReader.render_messages(
                brief,
                ordered,
                locale="en-US",
                include_usage_metadata=False,
            )
            artifacts[f"{prefix}/reader_prompt.md"] = _messages_markdown(reader_messages)
            artifacts[f"{prefix}/reader_response.md"] = value["reader"]["raw_response"]
            artifacts[f"{prefix}/reader_result.json"] = value["reader"]
            judge_messages = JudgeRunner.render_messages(
                task.question,
                reference_answer,
                str(value["reader"]["answer"]),
                "en-US",
            )
            artifacts[f"{prefix}/judge_prompt.md"] = _messages_markdown(judge_messages)
            artifacts[f"{prefix}/judge_response.md"] = value["judge"]["raw_response"]
            artifacts[f"{prefix}/judge_result.json"] = value["judge"]
            artifacts[f"{prefix}/metrics.json"] = value["metrics"]
        return artifacts

    def _write_artifacts(self, task_root: Path, artifacts: Mapping[str, object]) -> None:
        for relative, value in artifacts.items():
            path = task_root / relative
            if isinstance(value, str) and path.suffix in {".md", ".txt"}:
                atomic_text(path, value)
            else:
                atomic_json(path, value)

    def _run_task(self, task: OnlineTask) -> dict[str, Any]:
        started = perf_counter()
        task_root = self.output_root / "tasks" / safe_task_name(task.task_id)
        task_root.mkdir(parents=True, exist_ok=True)
        atomic_json(task_root / "status.json", {"status": "running", "task_id": task.task_id})
        atomic_json(task_root / "config.json", self.config_payload)
        atomic_text(task_root / "git_commit.txt", self.commit)
        usage_before = len(self.usage.records())
        embedding_before = len(jsonl_rows(self.embedding_usage_path))
        context = self.context_builder.build(
            task,
            agent_features={
                "model": self.config.model_id,
                "embedding_model": self.config.embedding_model_id,
                "tools": "none",
            },
        )
        atomic_json(task_root / "context.json", context.canonical_dict())
        atomic_text(task_root / "context_rendered.md", render_context(context))
        bundles = RawTurnMemoryBackend().build(task)
        pool, retrieval_trace = self._candidate_pool(task, bundles, task_root)
        brief = build_task_brief(task)
        methods, selections = self._online_methods(task, brief, context, pool)
        diagnostic, reference_answer = self._evaluate(task, pool, methods)
        usage_after = self.usage.records()
        embedding_after = jsonl_rows(self.embedding_usage_path)
        task_usage = [record.to_dict() for record in usage_after[usage_before:]] + list(
            embedding_after[embedding_before:]
        )
        row = {
            "status": "complete",
            "protocol_version": self.protocol_version,
            "task_id": task.task_id,
            "git_commit": self.commit,
            "config_hash": self.config_hash,
            "context": context.canonical_dict(),
            "candidate_pool_hash": canonical_hash(pool.to_dict()),
            "candidate_pool": pool.to_dict(),
            "retrieval_trace": {
                key: value for key, value in retrieval_trace.items() if key != "provenance"
            },
            "methods": methods,
            "candidate_diagnostic": diagnostic,
            "api_usage": task_usage,
            "elapsed_seconds": perf_counter() - started,
        }
        artifacts = self._method_artifacts(
            task,
            brief,
            pool,
            methods,
            selections,
            reference_answer,
        )
        artifacts["usage.json"] = task_usage
        artifacts["status.json"] = {
            "status": "evaluated_pending_append",
            "task_id": task.task_id,
        }
        self._write_artifacts(task_root, artifacts)
        return row

    def _write_progress(
        self,
        *,
        status: str,
        completed: int,
        failed: int,
        current_task: str | None,
        last_successful_task: str | None,
        started_at: float,
    ) -> None:
        atomic_json(
            self.output_root / "progress.json",
            {
                "status": status,
                "stage": self.stage_label,
                "stage_completed": completed,
                "stage_expected": len(self.online_tasks),
                "completed": completed,
                "expected": len(self.online_tasks),
                "failed": failed,
                "overall_progress": completed / max(len(self.online_tasks), 1),
                "current_task": current_task,
                "last_successful_task": last_successful_task,
                "chat_requests": self.chat_budget.used,
                "chat_request_limit": self.config.chat_call_limit,
                "elapsed_seconds": perf_counter() - started_at,
                "git_commit": self.commit,
            },
        )

    def _write_reports(self, completed: int, *, force: bool = False) -> None:
        if force or (completed and completed % 3 == 0):
            write_context_mvp_report(
                self.output_root,
                self.live_report_path,
                expected=len(self.online_tasks),
                chat_limit=self.config.chat_call_limit,
                title=self.report_title,
            )
        if completed in self.snapshot_counts:
            write_context_mvp_report(
                self.output_root,
                ROOT / "reports" / "live" / "snapshots" / f"{self.snapshot_prefix}-{completed:02d}.md",
                expected=len(self.online_tasks),
                chat_limit=self.config.chat_call_limit,
                title=self.report_title,
            )

    def run(self, *, task_ids: Sequence[str] | None = None) -> int:
        started_at = perf_counter()
        self._assert_commit()
        existing_rows = jsonl_rows(self.output_root / "results.jsonl")
        complete: dict[str, dict] = {}
        for row in existing_rows:
            if (
                row.get("protocol_version") != self.protocol_version
                or row.get("git_commit") != self.commit
                or row.get("config_hash") != self.config_hash
            ):
                raise ValueError("Context MVP results mix protocols, commits, or configurations")
            task_id = str(row["task_id"])
            if task_id in complete:
                raise ValueError(f"duplicate completed Context MVP row: {task_id}")
            complete[task_id] = row
        requested = set(task_ids or self.manifest["ids"])
        unknown = requested.difference(self.manifest["ids"])
        if unknown:
            raise ValueError(f"task IDs are outside the frozen manifest: {sorted(unknown)}")
        pending = [
            task
            for task in self.online_tasks
            if task.task_id in requested and task.task_id not in complete
        ]
        completed_now = 0
        failure_count = 0
        last_success = next(reversed(complete), None)
        previous_systemic_key: object | None = None
        consecutive_systemic = 0
        hard_stop = False
        self._write_progress(
            status="running",
            completed=len(complete),
            failed=0,
            current_task=pending[0].task_id if pending else None,
            last_successful_task=last_success,
            started_at=started_at,
        )
        for task in pending:
            self._assert_commit()
            try:
                row = self._run_task(task)
                append_jsonl(self.output_root / "results.jsonl", row)
                completed_now += 1
                last_success = task.task_id
                previous_systemic_key = None
                consecutive_systemic = 0
                atomic_json(
                    self.output_root / "tasks" / safe_task_name(task.task_id) / "status.json",
                    {"status": "complete", "task_id": task.task_id},
                )
                completed_total = len(complete) + completed_now
                self._write_progress(
                    status="running",
                    completed=completed_total,
                    failed=failure_count,
                    current_task=None,
                    last_successful_task=last_success,
                    started_at=started_at,
                )
                self._write_reports(completed_total)
            except Exception as error:
                failure_count += 1
                failure = {
                    "status": "incomplete",
                    "task_id": task.task_id,
                    "git_commit": self.commit,
                    "config_hash": self.config_hash,
                    "error_type": type(error).__name__,
                    "error": str(error),
                    "last_successful_task": last_success,
                    "chat_requests": self.chat_budget.used,
                }
                append_jsonl(self.output_root / "failures.jsonl", failure)
                task_root = self.output_root / "tasks" / safe_task_name(task.task_id)
                atomic_json(task_root / "status.json", failure)
                provider_error = type(error).__name__ in {
                    "APIConnectionError",
                    "APIStatusError",
                    "APITimeoutError",
                    "RateLimitError",
                    "TimeoutError",
                }
                systemic_key = (
                    type(error)
                    if isinstance(error, MarkdownParseFailure) or provider_error
                    else (type(error), str(error))
                )
                consecutive_systemic = (
                    consecutive_systemic + 1
                    if systemic_key == previous_systemic_key
                    else 1
                )
                previous_systemic_key = systemic_key
                hard_stop = isinstance(error, ChatCallLimitReached) or consecutive_systemic >= 2
                self._write_progress(
                    status="hard_stopped" if hard_stop else "running_with_failures",
                    completed=len(complete) + completed_now,
                    failed=failure_count,
                    current_task=task.task_id,
                    last_successful_task=last_success,
                    started_at=started_at,
                )
                if hard_stop:
                    record_change(
                        ROOT / "reports" / "live" / "change_log.md",
                        event_type="context_mvp_systemic_stop",
                        commit=self.commit,
                        config_hash=self.config_hash,
                        detail=f"Context MVP stopped at {task.task_id}: {type(error).__name__}",
                    )
                    break
        completed_total = len(complete) + completed_now
        final_status = (
            "hard_stopped"
            if hard_stop
            else "complete"
            if completed_total == len(self.online_tasks)
            else "incomplete_failures_require_repair"
            if failure_count
            else "paused"
        )
        self._write_progress(
            status=final_status,
            completed=completed_total,
            failed=failure_count,
            current_task=None,
            last_successful_task=last_success,
            started_at=started_at,
        )
        self._write_reports(completed_total, force=True)
        if completed_total == len(self.online_tasks) or hard_stop:
            write_context_mvp_report(
                self.output_root,
                self.final_report_path,
                expected=len(self.online_tasks),
                chat_limit=self.config.chat_call_limit,
                title=self.report_title,
            )
        if failure_count:
            raise RuntimeError(
                f"Context MVP pass ended with {failure_count} incomplete task(s); completed={completed_total}"
            )
        return completed_now


def _configure_siliconflow() -> None:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    key = (
        os.getenv("SILICONFLOW_API_KEY")
        or os.getenv("OPENAI_COMPATIBLE_API_KEY")
        or os.getenv("EMBEDDING_API_KEY")
    )
    if not key:
        raise RuntimeError("SILICONFLOW_API_KEY is required for the Context MVP run")
    os.environ["OPENAI_COMPATIBLE_API_KEY"] = key
    os.environ["OPENAI_COMPATIBLE_BASE_URL"] = "https://api.siliconflow.cn/v1"
    os.environ["EMBEDDING_API_KEY"] = key
    os.environ["EMBEDDING_BASE_URL"] = "https://api.siliconflow.cn/v1"
    os.environ["MODEL_TEMPERATURE"] = str(TEMPERATURE)
    os.environ["LLM_DISABLE_THINKING"] = "true"
    os.environ["LLM_SDK_MAX_RETRIES"] = "0"
    os.environ["LLM_CALL_MAX_ATTEMPTS"] = "1"


def _real_dependencies():
    model_factory = _real_model_factory()
    from llm.embeddings import get_openai_embedding
    from transformers import AutoTokenizer

    def embedder(texts: Sequence[str]):
        return get_openai_embedding(
            list(texts), model=EMBEDDING_MODEL_ID, batch_size=96
        )

    tokenizer = AutoTokenizer.from_pretrained(EMBEDDING_MODEL_ID, use_fast=True)
    if not getattr(tokenizer, "is_fast", False):
        raise RuntimeError("Context MVP requires a fast BGE-M3 tokenizer")
    return model_factory, embedder, tokenizer


def _real_model_factory():
    _configure_siliconflow()
    from llm.controller import LLM

    def model_factory(task_id: str, role: str):
        return ExplicitMarkdownModel(LLM(), MODEL_ID)

    return model_factory


def _ensure_development_inputs(dev_manifest: Mapping[str, Any]) -> Path:
    root = scientific_input_root(dev_manifest, "development")
    required = (root / "online.json", root / "evaluation.json", root / "metadata.json")
    if not all(path.is_file() for path in required):
        subprocess.run(
            [
                str(ROOT / ".venv" / "Scripts" / "python.exe"),
                "-m",
                "experiments.prepare_longmemeval_scientific_inputs",
                "--split",
                "development",
            ],
            cwd=ROOT,
            check=True,
        )
    return root


def _evaluation_loader(path: Path):
    def load(task_id: str) -> Mapping[str, Any]:
        values = json.loads(path.read_text(encoding="utf-8"))
        if task_id not in values:
            raise KeyError(f"missing offline evaluation label for {task_id}")
        return values[task_id]

    return load


def run_cli(*, task_ids: Sequence[str] | None = None) -> int:
    manifest = load_context_mvp_manifest()
    dev_manifest = json.loads(DEV_MANIFEST_PATH.read_text(encoding="utf-8"))
    commit = git_commit(require_clean=True)
    input_root = _ensure_development_inputs(dev_manifest)
    online_values = json.loads((input_root / "online.json").read_text(encoding="utf-8"))
    assert_online_only(online_values)
    by_id = {str(value["task_id"]): value for value in online_values}
    ordered = tuple(to_online_task(by_id[task_id]) for task_id in manifest["ids"])
    model_factory, embedder, tokenizer = _real_dependencies()
    runner = ContextMvpRunner(
        manifest=manifest,
        commit=commit,
        output_root=output_root_for(commit),
        online_tasks=ordered,
        evaluation_loader=_evaluation_loader(input_root / "evaluation.json"),
        embedder=embedder,
        tokenizer=tokenizer,
        model_factory=model_factory,
    )
    record_change(
        ROOT / "reports" / "live" / "change_log.md",
        event_type="context_mvp_formal_run",
        commit=commit,
        config_hash=runner.config_hash,
        detail="Started the frozen LongMemEval 12-task Context MVP; no 60/440/LoCoMo entry is reachable.",
    )
    return runner.run(task_ids=task_ids)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--task-id",
        action="append",
        dest="task_ids",
        help="Run or repair only a frozen dev12 task ID; repeat for multiple tasks.",
    )
    args = parser.parse_args()
    run_cli(task_ids=args.task_ids)


if __name__ == "__main__":
    main()
