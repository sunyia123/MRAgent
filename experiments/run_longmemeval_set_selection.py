from __future__ import annotations

import argparse
import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter
from typing import Any, Mapping, Sequence

from adapters.memory.raw_turn_backend import RawTurnMemoryBackend
from experience_control.core.config import SelectionConfig
from experience_control.core.models import CandidatePool, MemoryBundle, OnlineTask, TaskBrief
from experience_control.reader import ContentCachedReader
from experience_control.reporting.longmemeval_set_selection import write_report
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
from experience_control.selection.batch_pointwise_scorer import (
    PROMPT_VERSION as BATCH_POINTWISE_PROMPT,
    BatchPointwiseScorer,
)
from experience_control.selection.set_control_verifier import (
    PROMPT_VERSION as SET_CONTROL_PROMPT,
    SetControlVerifier,
)
from experience_control.selection.set_selector import (
    PROMPT_VERSION as SET_SELECTOR_PROMPT,
    SetSelector,
)
from experience_control.selection.set_verifier import (
    PROMPT_VERSION as SET_VERIFIER_PROMPT,
    SetVerifier,
)
from experience_control.selection.token_counter import fixed_token_count
from experience_control.storage import CandidatePoolStore
from experiments.run_longmemeval_nested import (
    ExplicitModel,
    NestedLongMemEvalRunner,
    _configure_siliconflow,
    _load_evaluation,
    _result_value,
)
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
    scientific_input_root,
    to_online_task,
)


FORMAL_PROTOCOL = "longmemeval-set-selection-v1"
LEGACY_SEQUENTIAL_COMMIT = "d13bdcef96dcdf1de772572302f901fc5148d6d4"
QUERY_PREPROCESSING_VERSION = "raw-turn-query-v2-normalized"
PROMPT_VERSIONS = {
    "task": "static-set-task-v1",
    "l3_batch_pointwise": BATCH_POINTWISE_PROMPT,
    "l4_set_selector": SET_SELECTOR_PROMPT,
    "l5_set_verifier": SET_VERIFIER_PROMPT,
    "l6_set_control": SET_CONTROL_PROMPT,
    "reader": "fixed-reader-v1",
    "judge": "judge-markdown-v1",
}
EVIDENCE_REGISTRY = {
    "embedding": {
        "evidence_id": "LongMemEval候选池召回与成本诊断",
        "paper_target": "LongMemEval集合选择结果-候选池诊断与成本表",
    },
    "l3_batch_scorer": {
        "evidence_id": "关系盲批量评分与集合选择比较",
        "paper_target": "LongMemEval集合选择机制表",
    },
    "l4_set_selector": {
        "evidence_id": "最小充分经验集选择主比较",
        "paper_target": "LongMemEval集合选择主结果表",
    },
    "l5_set_verifier": {
        "evidence_id": "关系感知集合充分性验证",
        "paper_target": "LongMemEval集合验证消融表",
    },
    "l6_control_verifier": {
        "evidence_id": "关系盲等调用复核",
        "paper_target": "LongMemEval等调用控制表",
    },
    "reader": {
        "evidence_id": "固定Reader任务结果",
        "paper_target": "LongMemEval主结果与方法差异表",
    },
    "judge": {
        "evidence_id": "固定Judge语义正确性",
        "paper_target": "LongMemEval主结果与失败类型表",
    },
}


def _attribute_usage(value: Mapping[str, Any]) -> dict[str, Any]:
    role = str(value.get("role", ""))
    responsibility = EVIDENCE_REGISTRY.get(
        role,
        {
            "evidence_id": "未登记角色",
            "paper_target": "不得进入正式统计",
        },
    )
    return {**dict(value), **responsibility}


def output_root_for(commit: str, output_name: str) -> Path:
    return ROOT / "runs" / "scientific" / "longmemeval_set" / commit / output_name


@dataclass(frozen=True)
class SetSelectionExperimentConfig:
    candidate_k: int = 12
    selected_k: int = 4
    selected_token_limit: int = 2048
    rrf_k: int = 60
    verification_confidence_threshold: float = 0.7
    max_parse_retries: int = 2
    model_id: str = MODEL_ID
    embedding_model_id: str = EMBEDDING_MODEL_ID
    temperature: float = TEMPERATURE
    chunker_version: str = PREPROCESSING_VERSION
    tokenizer_model_id: str = EMBEDDING_MODEL_ID
    max_chunk_tokens: int = MAX_CHUNK_TOKENS
    chunk_overlap_tokens: int = CHUNK_OVERLAP_TOKENS
    prefer_sentence_boundary: bool = PREFER_SENTENCE_BOUNDARY
    query_preprocessing_version: str = QUERY_PREPROCESSING_VERSION

    def selection(self) -> SelectionConfig:
        return SelectionConfig(
            mode="set_conditioned",
            similarity_top_k=self.selected_k,
            max_candidates=self.candidate_k,
            max_selected_items=self.selected_k,
            max_selected_tokens=self.selected_token_limit,
            max_model_calls=4,
            max_pair_checks=0,
            max_parse_retries=self.max_parse_retries,
            selector_temperature=self.temperature,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_set_task(task: OnlineTask, config: SetSelectionExperimentConfig) -> TaskBrief:
    return TaskBrief(
        task_id=task.task_id,
        objective=f"回答当前问题：{task.question}",
        known_information=(
            f"问题原文：{task.question}",
            f"问题时间：{task.temporal_anchor or '未提供'}",
            f"最多选择 {config.selected_k} 条经验",
            f"经验上下文预算 {config.selected_token_limit} token",
        ),
        unresolved_requirements=("从完整候选集合中构建最小充分经验集",),
        exclusions=("不使用标准答案、官方 evidence、question_type 或 Judge 结果",),
        temporal_anchor=task.temporal_anchor,
        raw_question=task.question,
    )


def _bundle_tokens(bundles: Sequence[MemoryBundle]) -> int:
    from experience_control.rendering.memory_card import render_memory_card

    return sum(fixed_token_count(render_memory_card(bundle)) for bundle in bundles)


class SetSelectionLongMemEvalRunner(NestedLongMemEvalRunner):
    def __init__(self, *args, legacy_cache_root: Path | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.legacy_cache_root = (
            None if legacy_cache_root is None else Path(legacy_cache_root)
        )
        self.imported_reader_keys: set[str] = set()
        self.imported_judge_keys: set[str] = set()
        self.config_payload = {
            "protocol": FORMAL_PROTOCOL,
            "git_commit": self.commit,
            "manifest_hash": canonical_hash(self.manifest),
            "config": self.config.to_dict(),
            "prompt_versions": PROMPT_VERSIONS,
            "evidence_registry": EVIDENCE_REGISTRY,
            "legacy_sequential_selector": "deprecated_not_mixed",
            "legacy_cache_source_commit": (
                None if self.legacy_cache_root is None else LEGACY_SEQUENTIAL_COMMIT
            ),
            "l2_execution": "independent_mragent_baseline",
        }
        self.config_hash = canonical_hash(self.config_payload)
        self.formal_retriever = HybridRetriever(
            candidate_k=self.config.candidate_k, rrf_k=self.config.rrf_k
        )
        self._import_legacy_content_caches()

    def _import_cache_file(
        self, source: Path, target: Path, imported_keys: set[str], cache_type: str
    ) -> None:
        if not source.is_file():
            return
        existing = {str(row["cache_key"]) for row in jsonl_rows(target)}
        for row in jsonl_rows(source):
            key = str(row["cache_key"])
            imported_keys.add(key)
            if key not in existing:
                append_jsonl(target, row)
                existing.add(key)
        import_record = {
            "cache_type": cache_type,
            "cache_replay": True,
            "equivalence_basis": "content_addressed_cache_key",
            "input_equivalence_hashes": sorted(imported_keys),
            "reused_from_commit": LEGACY_SEQUENTIAL_COMMIT,
            "source_path": str(source.resolve()),
        }
        import_path = self.output_root / "cache" / "imports.jsonl"
        if canonical_hash(import_record) not in {
            canonical_hash(row) for row in jsonl_rows(import_path)
        }:
            append_jsonl(import_path, import_record)

    def _import_legacy_content_caches(self) -> None:
        if self.legacy_cache_root is None:
            return
        self._import_cache_file(
            self.legacy_cache_root / "cache" / "reader_results.jsonl",
            self.output_root / "cache" / "reader_results.jsonl",
            self.imported_reader_keys,
            "reader",
        )
        self._import_cache_file(
            self.legacy_cache_root / "cache" / "judge_results.jsonl",
            self.output_root / "cache" / "judge_results.jsonl",
            self.imported_judge_keys,
            "judge",
        )

    def _annotate_cache_replay(self, methods: Mapping[str, dict[str, Any]]) -> None:
        for result in methods.values():
            reader = result.get("reader", {})
            reader_key = str(reader.get("cache_key", ""))
            if reader.get("cached") and reader_key in self.imported_reader_keys:
                reader.update(
                    {
                        "cache_replay": True,
                        "equivalence_verified": True,
                        "input_equivalence_hash": reader_key,
                        "reused_from_commit": LEGACY_SEQUENTIAL_COMMIT,
                    }
                )
            judge = result.get("judge", {})
            judge_key = str(judge.get("cache_key", ""))
            if judge.get("cached") and judge_key in self.imported_judge_keys:
                judge.update(
                    {
                        "cache_replay": True,
                        "equivalence_verified": True,
                        "input_equivalence_hash": judge_key,
                        "reused_from_commit": LEGACY_SEQUENTIAL_COMMIT,
                    }
                )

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
        value = {
            "status": status,
            "stage": f"LongMemEval {self.manifest['split']} set selection",
            "completed": completed,
            "failed": failed,
            "expected": len(self.online_tasks),
            "progress": completed / max(len(self.online_tasks), 1),
            "last_successful_task": last_successful_task,
            "current_task": current_task,
            "elapsed_seconds": perf_counter() - started_at,
            "config_hash": self.config_hash,
            "git_commit": self.commit,
        }
        path = self.output_root / "progress.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, delete=False
        ) as output:
            json.dump(value, output, ensure_ascii=False, indent=2)
            output.write("\n")
            temporary = Path(output.name)
        os.replace(temporary, path)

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
        pool = retrieval.pool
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
            CandidatePoolStore().freeze(
                self.output_root / "candidate_pools" / f"{task.task_id}.json",
                pool,
            )
        try:
            provenance_reference = provenance_path.resolve().relative_to(
                ROOT.resolve()
            ).as_posix()
        except ValueError:
            provenance_reference = str(provenance_path.resolve())
        return pool, {
            "preprocessing_version": self.config.chunker_version,
            "retrieval_policy": RETRIEVAL_POLICY,
            "turn_cache_keys": list(turns.cache_keys),
            "turn_cache_hit": turns.cache_hit,
            "turn_cache_hits": list(turns.cache_hits),
            "query_cache_key": query.cache_keys[0],
            "query_cache_hit": query.cache_hit,
            "chunk_count": len(chunked.chunks),
            "parent_turn_count": len(bundles),
            "highest_chunk_ids": list(retrieval.highest_chunk_ids),
            "provenance_path": provenance_reference,
            "provenance_hash": canonical_hash(provenance),
        }, retrieval.prompt_bundles

    def _run_online_methods(
        self, task: OnlineTask, pool: CandidatePool, brief: TaskBrief
    ) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
        l3 = BatchPointwiseScorer(
            self._model(task.task_id, "l3_batch_scorer", BATCH_POINTWISE_PROMPT),
            temperature=self.config.temperature,
            max_parse_retries=self.config.max_parse_retries,
        ).score(
            brief,
            pool,
            max_selected_items=self.config.selected_k,
            max_selected_tokens=self.config.selected_token_limit,
        )
        l4 = SetSelector(
            self._model(task.task_id, "l4_set_selector", SET_SELECTOR_PROMPT),
            temperature=self.config.temperature,
            max_parse_retries=self.config.max_parse_retries,
            confidence_threshold=self.config.verification_confidence_threshold,
        ).select(
            brief,
            pool,
            max_selected_items=self.config.selected_k,
            max_selected_tokens=self.config.selected_token_limit,
        )
        l5 = SetVerifier(
            self._model(task.task_id, "l5_set_verifier", SET_VERIFIER_PROMPT),
            temperature=self.config.temperature,
            max_parse_retries=self.config.max_parse_retries,
        ).verify(
            brief,
            pool,
            l4,
            max_selected_items=self.config.selected_k,
            max_selected_tokens=self.config.selected_token_limit,
        )
        l6 = SetControlVerifier(
            self._model(task.task_id, "l6_control_verifier", SET_CONTROL_PROMPT),
            temperature=self.config.temperature,
            max_parse_retries=self.config.max_parse_retries,
        ).verify(
            brief,
            pool,
            l4,
            max_selected_items=self.config.selected_k,
            max_selected_tokens=self.config.selected_token_limit,
        )
        if l5.triggered != l6.triggered:
            raise RuntimeError("L5 and L6 must use the same programmatic trigger")
        selected = {
            "L0": (),
            "L1": tuple(pool.candidates[: self.config.selected_k]),
            "L3": l3.selected_bundles,
            "L4": l4.selected_bundles,
            "L5": l5.selected_bundles,
            "L6": l6.selected_bundles,
        }
        traces = {
            "L0": {"condition_id": "L0", "rule": "no_memory", "model_call_count": 0},
            "L1": {
                "condition_id": "L1",
                "rule": "frozen_hybrid_top4",
                "model_call_count": 0,
                "candidate_ids": [bundle.memory_id for bundle in selected["L1"]],
            },
            "L3": l3.to_dict(),
            "L4": l4.to_dict(),
            "L5": {**l5.to_dict(), "base_l4_selection": l4.to_dict()},
            "L6": {**l6.to_dict(), "base_l4_selection": l4.to_dict()},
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
        return methods, {"l4": l4, "l5": l5, "l6": l6, "selected": selected}

    def _run_task(
        self, task: OnlineTask, last_successful_task: str | None
    ) -> dict[str, Any]:
        started = perf_counter()
        usage_before = len(self.usage.records())
        embedding_before = len(jsonl_rows(self.embedding_usage_path))
        bundles = RawTurnMemoryBackend().build(task)
        pool, embedding_cache, prompt_bundles = self._candidate_pool(task, bundles)
        brief = build_set_task(task, self.config)
        methods, _ = self._run_online_methods(task, pool, brief)
        methods, candidate_diagnostic = self._evaluate(
            task, brief, prompt_bundles, pool, methods
        )
        self._annotate_cache_replay(methods)
        usage_after = self.usage.records()
        embedding_after = jsonl_rows(self.embedding_usage_path)
        return {
            "status": "complete",
            "protocol": FORMAL_PROTOCOL,
            "task_id": task.task_id,
            "git_commit": self.commit,
            "config_hash": self.config_hash,
            "config": self.config_payload,
            "candidate_pool_hash": canonical_hash(pool.to_dict()),
            "candidate_pool": pool.to_dict(),
            "embedding_cache": embedding_cache,
            "methods": methods,
            "candidate_diagnostic": candidate_diagnostic,
            "api_usage": [
                _attribute_usage(record.to_dict())
                for record in usage_after[usage_before:]
            ]
            + [
                _attribute_usage(value)
                for value in embedding_after[embedding_before:]
            ],
            "elapsed_seconds": perf_counter() - started,
            "previous_successful_task": last_successful_task,
        }

    def run(self, *, limit: int | None = None) -> int:
        started_at = perf_counter()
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
        repeated_error = None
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
                last_success = task.task_id
                completed_now += 1
                repeated_error = None
                repeated_count = 0
                if self.report_path is not None:
                    write_report(
                        output_roots=self.report_roots
                        or (
                            (
                                str(self.manifest["split"]),
                                self.output_root,
                                len(self.online_tasks),
                            ),
                        ),
                        report_path=self.report_path,
                    )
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
                repeated_count = repeated_count + 1 if signature == repeated_error else 1
                repeated_error = signature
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
                failures.append((task.task_id, *signature))
                self._write_progress(
                    status="running_with_failures",
                    completed=len(complete) + completed_now,
                    failed=len(failures),
                    last_successful_task=last_success,
                    current_task=task.task_id,
                    started_at=started_at,
                )
                if repeated_count >= 3:
                    break
        if failures:
            self._write_progress(
                status="incomplete_failures_require_repair",
                completed=len(complete) + completed_now,
                failed=len(failures),
                last_successful_task=last_success,
                current_task=None,
                started_at=started_at,
            )
            raise RuntimeError(
                "set-selection run completed its pass with isolated failures: "
                + "; ".join(
                    f"{task_id}={error_type}: {message}"
                    for task_id, error_type, message in failures
                )
            )
        self._write_progress(
            status=(
                "complete"
                if len(complete) + completed_now == len(self.online_tasks)
                else "paused"
            ),
            completed=len(complete) + completed_now,
            failed=0,
            last_successful_task=last_success,
            current_task=None,
            started_at=started_at,
        )
        return completed_now


def _real_dependencies():
    _configure_siliconflow()
    from llm.controller import LLM
    from llm.embeddings import get_openai_embedding
    from transformers import AutoTokenizer

    def model_factory(task_id: str, role: str):
        return ExplicitModel(LLM(), MODEL_ID)

    def embedder(texts: Sequence[str]):
        return get_openai_embedding(
            list(texts), model=EMBEDDING_MODEL_ID, batch_size=96
        )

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


def _require_main_configuration(
    output_root: Path, config: SetSelectionExperimentConfig
) -> None:
    path = output_root.parent / "frozen_configuration.json"
    if not path.is_file():
        raise RuntimeError(
            "main_test requires python -m experiments.freeze_set_selection_config"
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
    output_root = output_root_for(commit, output_name)
    config = SetSelectionExperimentConfig()
    if split == "main_test":
        _require_main_configuration(output_root, config)
    input_root = scientific_input_root(manifest, split)
    _ensure_inputs(split, input_root)
    online_values = json.loads((input_root / "online.json").read_text(encoding="utf-8"))
    assert_online_only(online_values)
    by_id = {value["task_id"]: value for value in online_values}
    ordered = [to_online_task(by_id[task_id]) for task_id in manifest["ids"]]
    model_factory, embedder, tokenizer = _real_dependencies()
    report_roots = (("development", output_root_for(commit, "dev60"), 60),)
    if split == "main_test":
        report_roots += (("main_test", output_root, 440),)
    runner = SetSelectionLongMemEvalRunner(
        manifest=manifest,
        commit=commit,
        output_root=output_root,
        online_tasks=ordered,
        evaluation_loader=_load_evaluation(input_root / "evaluation.json"),
        embedder=embedder,
        tokenizer=tokenizer,
        model_factory=model_factory,
        config=config,
        report_path=ROOT / "reports" / "LongMemEval_集合选择结果.md",
        report_roots=report_roots,
        legacy_cache_root=(
            ROOT
            / "runs"
            / "scientific"
            / "longmemeval"
            / LEGACY_SEQUENTIAL_COMMIT
            / "dev60"
            if split == "development"
            else None
        ),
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
