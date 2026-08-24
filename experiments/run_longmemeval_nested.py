from __future__ import annotations

import argparse
import json
import os
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from time import perf_counter
from typing import Any, Callable, Mapping, Sequence

from adapters.memory.raw_turn_backend import RawTurnMemoryBackend
from experience_control.core.config import SelectionConfig
from experience_control.core.models import CandidatePool, MemoryBundle, OnlineTask, TaskBrief
from experience_control.evaluation import (
    JudgeRunner,
    RoleTrackedMarkdownModel,
    UsageRecorder,
    compute_task_metrics,
)
from experience_control.reader import ContentCachedReader
from experience_control.retrieval import (
    CHUNK_OVERLAP_TOKENS,
    MAX_CHUNK_TOKENS,
    PREPROCESSING_VERSION,
    EmbeddingCache,
    HybridTurnRetriever,
    RawTurnChunker,
)
from experience_control.retrieval.hybrid_turn_retriever import (
    CHUNKED_RETRIEVAL_POLICY,
    RETRIEVAL_POLICY,
)
from experience_control.selection import (
    IndependentSelector,
    SetConditionedSelector,
    build_static_task,
    derive_l5_l6,
    fixed_token_count,
    run_l3,
    run_l4,
)
from experience_control.selection.nested import PROMPT_VERSIONS as NESTED_PROMPTS
from experience_control.storage import CachedMarkdownModel, CandidatePoolStore
from experiments.scientific_common import (
    EMBEDDING_MODEL_ID,
    MODEL_ID,
    ROOT,
    SCIENTIFIC_PROTOCOL,
    TEMPERATURE,
    append_jsonl,
    assert_online_only,
    canonical_hash,
    git_commit,
    jsonl_rows,
    load_manifest,
    scientific_input_root,
    scientific_output_root,
    to_online_task,
)


Embedder = Callable[[Sequence[str]], Sequence[Sequence[float]]]
ModelFactory = Callable[[str, str], Any]
EvaluationLoader = Callable[[str], Mapping[str, Any]]


@dataclass(frozen=True)
class NestedExperimentConfig:
    candidate_k: int = 12
    selected_k: int = 4
    selected_token_limit: int = 2048
    rrf_k: int = 60
    max_parse_retries: int = 2
    model_id: str = MODEL_ID
    embedding_model_id: str = EMBEDDING_MODEL_ID
    temperature: float = TEMPERATURE
    raw_turn_preprocessing_version: str = PREPROCESSING_VERSION
    tokenizer_model_id: str = EMBEDDING_MODEL_ID
    max_chunk_tokens: int = MAX_CHUNK_TOKENS
    chunk_overlap_tokens: int = CHUNK_OVERLAP_TOKENS

    def selection(self) -> SelectionConfig:
        return SelectionConfig(
            mode="set_conditioned",
            similarity_top_k=self.selected_k,
            max_candidates=self.candidate_k,
            max_selected_items=self.selected_k,
            max_selected_tokens=self.selected_token_limit,
            max_model_calls=36,
            max_pair_checks=6,
            max_parse_retries=self.max_parse_retries,
            selector_temperature=self.temperature,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _bundle_tokens(bundles: Sequence[MemoryBundle]) -> int:
    from experience_control.rendering.memory_card import render_memory_card

    return sum(fixed_token_count(render_memory_card(bundle)) for bundle in bundles)


def _pool_hash(pool: CandidatePool) -> str:
    return canonical_hash(pool.to_dict())


def _result_value(result) -> dict[str, Any]:
    return {
        "answer": result.result.answer,
        "cited_memory_ids": list(result.result.cited_memory_ids),
        "rationale": result.result.rationale,
        "raw_response": result.result.raw_response,
        "cache_key": result.cache_key,
        "cached": result.cached,
    }


def _l3_trace(value: Mapping[str, Any]) -> dict[str, Any]:
    return {
        key: (
            [bundle.to_dict() for bundle in child]
            if key == "selected_bundles"
            else child
        )
        for key, child in value.items()
    }


def _selected_sources(bundles: Sequence[MemoryBundle]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    sessions = tuple(
        dict.fromkeys(
            source
            for bundle in bundles
            for source in bundle.source_session_ids
        )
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
    sessions = []
    for official in label.get("answer_session_ids", ()):
        local = official_to_local.get(str(official))
        if local:
            sessions.append(local)
    turns = []
    for evidence in label.get("turn_evidence", ()):
        local = official_to_local.get(str(evidence["session_id"]))
        if local:
            sessions.append(local)
            turns.append(f"{local}:{int(evidence['turn_index'])}")
    return tuple(dict.fromkeys(sessions)), tuple(dict.fromkeys(turns))


def _official_evidence_bundles(
    bundles: Sequence[MemoryBundle],
    reference_sessions: Sequence[str],
    reference_turns: Sequence[str],
) -> tuple[MemoryBundle, ...]:
    turn_ids = set(reference_turns)
    session_ids = set(reference_sessions)
    if turn_ids:
        return tuple(
            bundle
            for bundle in bundles
            if turn_ids.intersection(bundle.source_turn_ids)
        )
    return tuple(
        bundle
        for bundle in bundles
        if session_ids.intersection(bundle.source_session_ids)
    )


class NestedLongMemEvalRunner:
    def __init__(
        self,
        *,
        manifest: Mapping[str, Any],
        commit: str,
        output_root: Path,
        online_tasks: Sequence[OnlineTask],
        evaluation_loader: EvaluationLoader,
        embedder: Embedder,
        tokenizer,
        model_factory: ModelFactory,
        config: NestedExperimentConfig | None = None,
        report_path: Path | None = None,
        report_roots: Sequence[tuple[str, Path, int]] | None = None,
    ):
        self.manifest = dict(manifest)
        self.commit = commit
        self.output_root = Path(output_root)
        self.online_tasks = tuple(online_tasks)
        self.evaluation_loader = evaluation_loader
        self.embedder = embedder
        self.tokenizer = tokenizer
        self.model_factory = model_factory
        self.config = config or NestedExperimentConfig()
        self.report_path = report_path
        self.report_roots = tuple(report_roots or ())
        expected = list(self.manifest["ids"])
        if [task.task_id for task in self.online_tasks] != expected:
            raise ValueError("online task order must exactly match the frozen manifest")
        for task in self.online_tasks:
            assert_online_only(asdict(task))

        self.selection_config = self.config.selection()
        self.config_payload = {
            "protocol": SCIENTIFIC_PROTOCOL,
            "git_commit": self.commit,
            "manifest_hash": canonical_hash(self.manifest),
            "config": self.config.to_dict(),
            "prompt_versions": {
                **NESTED_PROMPTS,
                "reader": "fixed-reader-v1",
                "judge": "judge-markdown-v1",
            },
        }
        self.config_hash = canonical_hash(self.config_payload)
        self.usage = UsageRecorder(self.output_root / "usage.jsonl")
        self.embedding_usage_path = self.output_root / "embedding_usage.jsonl"
        self.embedding_cache = EmbeddingCache(
            ROOT / "runs" / "scientific" / "cache" / "embeddings"
        )
        self.retriever = HybridTurnRetriever(
            candidate_k=self.config.candidate_k, rrf_k=self.config.rrf_k
        )

    def _model(self, task_id: str, role: str, prompt_version: str):
        tracked = RoleTrackedMarkdownModel(
            self.model_factory(task_id, role),
            task_id=task_id,
            role=role,
            usage_recorder=self.usage,
        )
        return CachedMarkdownModel(
            tracked,
            self.output_root / "cache" / "markdown_calls.jsonl",
            model_id=self.config.model_id,
            prompt_version=prompt_version,
        )

    def _reader(self, task_id: str) -> ContentCachedReader:
        model = self._model(task_id, "reader", "fixed-reader-v1")
        return ContentCachedReader(
            model,
            self.output_root / "cache" / "reader_results.jsonl",
            model_id=self.config.model_id,
            temperature=self.config.temperature,
            max_retries=self.config.max_parse_retries,
        )

    def _judge(self, task_id: str) -> JudgeRunner:
        return JudgeRunner(
            self.model_factory(task_id, "judge"),
            self.output_root / "cache" / "judge_results.jsonl",
            usage_recorder=self.usage,
            temperature=self.config.temperature,
            max_parse_retries=self.config.max_parse_retries,
            judge_id=f"{self.config.model_id}:fixed-markdown-judge",
        )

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
        chunked = RawTurnChunker(
            self.tokenizer,
            max_tokens=self.config.max_chunk_tokens,
            overlap_tokens=self.config.chunk_overlap_tokens,
        ).chunk(bundles)
        turns = self.embedding_cache.texts(
            [chunk.text for chunk in chunked.chunks],
            model=self.config.embedding_model_id,
            preprocessing_version=self.config.raw_turn_preprocessing_version,
            embedder=self.embedder,
            batch_size=96,
        )
        query = self.embedding_cache.texts(
            [task.question],
            model=self.config.embedding_model_id,
            preprocessing_version="raw-turn-query-v1",
            embedder=self.embedder,
            batch_size=1,
        )
        vector_scores, prompt_bundles, highest_chunk_ids = (
            chunked.aggregate_embeddings(turns.vectors, query.vectors)
        )
        all_single_chunk = len(chunked.chunks) == len(bundles)
        pool = self.retriever.retrieve(
            task_id=task.task_id,
            question=task.question,
            temporal_anchor=task.temporal_anchor,
            bundles=bundles,
            turn_embeddings=None,
            query_embedding=query.vectors,
            vector_scores=vector_scores,
            prompt_bundles=prompt_bundles,
            retrieval_policy=(
                RETRIEVAL_POLICY
                if all_single_chunk
                else CHUNKED_RETRIEVAL_POLICY
            ),
        )
        provenance = chunked.provenance()
        provenance_path = (
            self.output_root / "chunk_provenance" / f"{task.task_id}.json"
        )
        provenance_payload = json.dumps(
            provenance, ensure_ascii=False, indent=2
        ) + "\n"
        if persist:
            if provenance_path.exists():
                if provenance_path.read_text(encoding="utf-8") != provenance_payload:
                    raise FileExistsError(
                        f"chunk provenance is already frozen: {provenance_path}"
                    )
            else:
                provenance_path.parent.mkdir(parents=True, exist_ok=True)
                provenance_path.write_text(
                    provenance_payload, encoding="utf-8", newline="\n"
                )
            path = self.output_root / "candidate_pools" / f"{task.task_id}.json"
            CandidatePoolStore().freeze(path, pool)
        try:
            provenance_reference = provenance_path.resolve().relative_to(
                ROOT.resolve()
            ).as_posix()
        except ValueError:
            provenance_reference = str(provenance_path.resolve())
        return pool, {
            "preprocessing_version": self.config.raw_turn_preprocessing_version,
            "turn_cache_keys": list(turns.cache_keys),
            "turn_cache_hit": turns.cache_hit,
            "turn_cache_hits": list(turns.cache_hits),
            "query_cache_key": query.cache_keys[0],
            "query_cache_hit": query.cache_hit,
            "chunk_count": len(chunked.chunks),
            "parent_turn_count": len(bundles),
            "highest_chunk_ids": list(highest_chunk_ids),
            "provenance_path": provenance_reference,
            "provenance_hash": canonical_hash(provenance),
        }, prompt_bundles

    def _run_online_methods(
        self, task: OnlineTask, pool: CandidatePool, brief: TaskBrief
    ) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
        l3 = run_l3(
            brief,
            pool,
            IndependentSelector(
                self._model(task.task_id, "l3_selector", NESTED_PROMPTS["l3_independent"]),
                temperature=self.config.temperature,
                max_parse_retries=self.config.max_parse_retries,
            ),
            self.selection_config,
        )
        l4 = run_l4(
            brief,
            pool,
            SetConditionedSelector(
                self._model(task.task_id, "l4_selector", NESTED_PROMPTS["l4_incremental"]),
                temperature=self.config.temperature,
                max_parse_retries=self.config.max_parse_retries,
            ),
            self.selection_config,
        )
        l5, l6 = derive_l5_l6(
            brief,
            pool,
            l4,
            pair_model=self._model(task.task_id, "pair", NESTED_PROMPTS["l5_batch_pair"]),
            control_model=self._model(task.task_id, "l6_control", NESTED_PROMPTS["l6_batch_control"]),
            config=self.selection_config,
        )
        selected = {
            "L0": (),
            "L1": tuple(pool.candidates[: self.config.selected_k]),
            "L3": tuple(l3["selected_bundles"]),
            "L4": l4.selected_bundles,
            "L5": l5.selected_bundles,
            "L6": l6.selected_bundles,
        }
        traces = {
            "L0": {"condition_id": "L0", "rule": "no_memory"},
            "L1": {
                "condition_id": "L1",
                "rule": "frozen_hybrid_top4",
                "candidate_ids": [bundle.memory_id for bundle in selected["L1"]],
            },
            "L3": _l3_trace(l3),
            "L4": l4.to_dict(),
            "L5": l5.to_dict(),
            "L6": l6.to_dict(),
        }
        reader = self._reader(task.task_id)
        methods = {}
        for condition in ("L0", "L1", "L3", "L4", "L5", "L6"):
            answer = reader.answer(brief, selected[condition])
            methods[condition] = {
                "selected_memory_ids": [
                    bundle.memory_id for bundle in selected[condition]
                ],
                "selected_token_count": _bundle_tokens(selected[condition]),
                "selection_trace": traces[condition],
                "reader": _result_value(answer),
            }
        return methods, {"l4": l4, "selected": selected}

    def _evaluate(
        self,
        task: OnlineTask,
        brief: TaskBrief,
        bundles: Sequence[MemoryBundle],
        pool: CandidatePool,
        methods: dict[str, dict[str, Any]],
    ) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
        label = dict(self.evaluation_loader(task.task_id))
        required = {"answer", "answer_session_ids", "question_type", "turn_evidence"}
        if not required.issubset(label):
            raise ValueError("evaluation label is missing required official fields")
        reference_sessions, reference_turns = _reference_sources(task, label)
        l7_bundles = _official_evidence_bundles(
            bundles, reference_sessions, reference_turns
        )
        l7_reader = self._reader(task.task_id).answer(brief, l7_bundles)
        methods["L7"] = {
            "selected_memory_ids": [bundle.memory_id for bundle in l7_bundles],
            "selected_token_count": _bundle_tokens(l7_bundles),
            "selection_trace": {
                "condition_id": "L7",
                "rule": "offline_official_evidence_upper_bound",
            },
            "reader": _result_value(l7_reader),
        }

        candidate_sessions, candidate_turns = _selected_sources(pool.candidates)
        judge = self._judge(task.task_id)
        for condition, result in methods.items():
            chosen = {
                bundle.memory_id: bundle for bundle in bundles
            }
            selected_bundles = tuple(
                chosen[memory_id]
                for memory_id in result["selected_memory_ids"]
                if memory_id in chosen
            )
            predicted_sessions, predicted_turns = _selected_sources(selected_bundles)
            answer = result["reader"]["answer"]
            judge_result = judge.evaluate_offline(
                task_id=f"{task.task_id}:{condition}",
                question=task.question,
                reference_answer=str(label["answer"]),
                predicted_answer=answer,
            )
            metrics = compute_task_metrics(
                task_id=f"{task.task_id}:{condition}",
                predicted_answer=answer,
                reference_answer=str(label["answer"]),
                judge_result=judge_result,
                predicted_session_ids=predicted_sessions,
                reference_session_ids=reference_sessions,
                predicted_turn_ids=predicted_turns,
                reference_turn_ids=reference_turns,
            )
            result["judge"] = asdict(judge_result)
            result["metrics"] = asdict(metrics)

        evidence_target = set(reference_turns or reference_sessions)
        candidate_values = set(candidate_turns if reference_turns else candidate_sessions)
        overlap = evidence_target.intersection(candidate_values)
        candidate_diagnostic = {
            "reference_session_ids": list(reference_sessions),
            "reference_turn_ids": list(reference_turns),
            "candidate_hit_at_12": None if not evidence_target else bool(overlap),
            "candidate_evidence_recall": (
                None if not evidence_target else len(overlap) / len(evidence_target)
            ),
            "candidate_official_evidence_upper_bound_correct": methods["L7"]["judge"]["correct"],
            "question_type": label["question_type"],
        }
        return methods, candidate_diagnostic

    def _run_task(self, task: OnlineTask, last_successful_task: str | None) -> dict[str, Any]:
        started = perf_counter()
        usage_before = len(self.usage.records())
        embedding_before = len(jsonl_rows(self.embedding_usage_path))
        bundles = RawTurnMemoryBackend().build(task)
        pool, embedding_cache, prompt_bundles = self._candidate_pool(task, bundles)
        brief = build_static_task(task, max_selected_items=self.config.selected_k)

        # The evaluation loader is intentionally unreachable until all L0-L6
        # selections and Reader answers have completed.
        methods, _ = self._run_online_methods(task, pool, brief)
        methods, candidate_diagnostic = self._evaluate(
            task, brief, prompt_bundles, pool, methods
        )
        usage_after = self.usage.records()
        embedding_after = jsonl_rows(self.embedding_usage_path)
        return {
            "status": "complete",
            "protocol": SCIENTIFIC_PROTOCOL,
            "task_id": task.task_id,
            "git_commit": self.commit,
            "config_hash": self.config_hash,
            "config": self.config_payload,
            "candidate_pool_hash": _pool_hash(pool),
            "candidate_pool": pool.to_dict(),
            "embedding_cache": embedding_cache,
            "methods": methods,
            "candidate_diagnostic": candidate_diagnostic,
            "api_usage": [
                record.to_dict() for record in usage_after[usage_before:]
            ]
            + list(embedding_after[embedding_before:]),
            "elapsed_seconds": perf_counter() - started,
            "previous_successful_task": last_successful_task,
        }

    def run(self, *, limit: int | None = None) -> int:
        results_path = self.output_root / "results.jsonl"
        existing_rows = jsonl_rows(results_path)
        complete = {}
        for row in existing_rows:
            task_id = str(row["task_id"])
            if task_id in complete:
                raise ValueError(f"duplicate completed result for {task_id}")
            if row.get("config_hash") != self.config_hash:
                raise ValueError("result file mixes different configurations")
            complete[task_id] = row
        last_success = next(reversed(complete), None)
        pending = [task for task in self.online_tasks if task.task_id not in complete]
        if limit is not None:
            pending = pending[:limit]
        failures = []
        completed_now = 0
        for task in pending:
            try:
                row = self._run_task(task, last_success)
                append_jsonl(results_path, row)
                last_success = task.task_id
                completed_now += 1
                completed_count = len(jsonl_rows(results_path))
                if self.report_path is not None:
                    from experience_control.reporting.longmemeval_scientific import (
                        write_report,
                    )

                    write_report(
                        output_roots=self.report_roots
                        or (
                            (str(self.manifest["split"]), self.output_root, len(self.online_tasks)),
                        ),
                        report_path=self.report_path,
                    )
            except Exception as error:
                append_jsonl(
                    self.output_root / "failures.jsonl",
                    {
                        "status": "failed",
                        "task_id": task.task_id,
                        "git_commit": self.commit,
                        "config_hash": self.config_hash,
                        "error_type": type(error).__name__,
                        "error": str(error),
                        "last_successful_task": last_success,
                        "results_path": str(results_path),
                    },
                )
                failures.append((task.task_id, type(error).__name__, str(error)))
                continue
        if failures:
            raise RuntimeError(
                "scientific run completed its pass with isolated failures: "
                + "; ".join(
                    f"{task_id}={error_type}: {message}"
                    for task_id, error_type, message in failures
                )
            )
        return completed_now


class ExplicitModel:
    def __init__(self, llm, model_id: str):
        self.llm = llm
        self.model_id = model_id

    def chat_markdown(self, messages, *, temperature):
        return self.llm.chat_markdown(
            messages, temperature=temperature, model=self.model_id
        )

    def consume_markdown_usage(self):
        return self.llm.consume_markdown_usage()


class RoutedExplicitModel:
    def __init__(self, router, llm_factory, model_id: str):
        self.router = router
        self.llm_factory = llm_factory
        self.model_id = model_id
        self.model = ExplicitModel(llm_factory(router.current_key), model_id)
        self._last_usage = None

    def chat_markdown(self, messages, *, temperature):
        from llm.siliconflow_key_router import is_balance_exhaustion_error

        routed_retries = 0
        while True:
            try:
                response = self.model.chat_markdown(
                    messages, temperature=temperature
                )
            except Exception as error:
                usage = self.model.consume_markdown_usage() or {}
                routed_retries += int(usage.get("retries", 0)) + 1
                if not is_balance_exhaustion_error(error):
                    self._last_usage = {
                        **usage,
                        "retries": max(0, routed_retries - 1),
                    }
                    raise
                next_key = self.router.rotate_key()
                self.model = ExplicitModel(
                    self.llm_factory(next_key), self.model_id
                )
                continue
            usage = self.model.consume_markdown_usage() or {}
            self._last_usage = {
                **usage,
                "retries": int(usage.get("retries", 0)) + routed_retries,
            }
            return response

    def consume_markdown_usage(self):
        usage = self._last_usage
        self._last_usage = None
        return usage


def _configure_siliconflow():
    from dotenv import load_dotenv
    from llm.siliconflow_key_router import (
        DEFAULT_POOL_ENV,
        DEFAULT_POOL_FILE,
        SiliconFlowKeyRouter,
    )

    load_dotenv(ROOT / ".env")
    if os.getenv(DEFAULT_POOL_ENV, "").strip():
        router = SiliconFlowKeyRouter.from_env()
    elif DEFAULT_POOL_FILE.is_file():
        router = SiliconFlowKeyRouter.from_file()
    else:
        key = (
            os.getenv("SILICONFLOW_API_KEY")
            or os.getenv("OPENAI_COMPATIBLE_API_KEY")
            or os.getenv("EMBEDDING_API_KEY")
        )
        if not key:
            raise RuntimeError(
                "SiliconFlow key pool or SILICONFLOW_API_KEY is required"
            )
        router = SiliconFlowKeyRouter((key,))
    key = router.select_key()
    os.environ["OPENAI_COMPATIBLE_API_KEY"] = key
    os.environ["OPENAI_COMPATIBLE_BASE_URL"] = "https://api.siliconflow.cn/v1"
    os.environ["EMBEDDING_API_KEY"] = key
    os.environ["EMBEDDING_BASE_URL"] = "https://api.siliconflow.cn/v1"
    os.environ["MODEL_TEMPERATURE"] = str(TEMPERATURE)
    os.environ["LLM_DISABLE_THINKING"] = "true"
    return router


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
        raise RuntimeError("raw-turn-chunk-v2 requires a fast BGE-M3 tokenizer")
    return model_factory, embedder, tokenizer


def _ensure_inputs(split: str, root: Path) -> None:
    required = (root / "online.json", root / "evaluation.json", root / "metadata.json")
    if all(path.is_file() for path in required):
        return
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


def _load_evaluation(path: Path) -> EvaluationLoader:
    def load(task_id: str) -> Mapping[str, Any]:
        values = json.loads(path.read_text(encoding="utf-8"))
        if task_id not in values:
            raise KeyError(f"missing evaluation label for {task_id}")
        return values[task_id]

    return load


def _require_main_configuration(output_root: Path, config: NestedExperimentConfig) -> None:
    path = output_root.parent / "frozen_configuration.json"
    if not path.is_file():
        raise RuntimeError(
            "main_test requires python -m experiments.freeze_longmemeval_config"
        )
    value = json.loads(path.read_text(encoding="utf-8"))
    if (
        value.get("status") != "frozen_after_complete_dev60"
        or value.get("git_commit") != output_root.parent.name
        or value.get("config") != config.to_dict()
    ):
        raise ValueError("main_test frozen configuration does not match this commit")


def run_cli(split: str, *, limit: int | None = None) -> int:
    manifest, _, output_name = load_manifest(split)
    commit = git_commit(require_clean=True)
    output_root = scientific_output_root(commit, output_name)
    config = NestedExperimentConfig()
    if split == "main_test":
        _require_main_configuration(output_root, config)
    input_root = scientific_input_root(manifest, split)
    _ensure_inputs(split, input_root)
    online_values = json.loads((input_root / "online.json").read_text(encoding="utf-8"))
    assert_online_only(online_values)
    by_id = {value["task_id"]: value for value in online_values}
    ordered = [to_online_task(by_id[task_id]) for task_id in manifest["ids"]]
    model_factory, embedder, tokenizer = _real_dependencies()
    report_roots = (
        ("development", scientific_output_root(commit, "dev60"), 60),
    )
    if split == "main_test":
        report_roots += (("main_test", output_root, 440),)
    runner = NestedLongMemEvalRunner(
        manifest=manifest,
        commit=commit,
        output_root=output_root,
        online_tasks=ordered,
        evaluation_loader=_load_evaluation(input_root / "evaluation.json"),
        embedder=embedder,
        tokenizer=tokenizer,
        model_factory=model_factory,
        config=config,
        report_path=ROOT / "reports" / "LongMemEval_经验选择结果.md",
        report_roots=report_roots,
    )
    return runner.run(limit=limit)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("development", "main_test"), required=True)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    run_cli(args.split, limit=args.limit)


if __name__ == "__main__":
    main()
