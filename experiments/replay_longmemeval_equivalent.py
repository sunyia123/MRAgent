from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from adapters.memory.raw_turn_backend import RawTurnMemoryBackend
from experience_control.core.models import MemoryBundle
from experience_control.evaluation import JudgeRunner
from experience_control.reader import ContentCachedReader
from experience_control.reporting.longmemeval_scientific import write_report
from experience_control.retrieval import RawTurnChunker
from experience_control.selection import build_static_task
from experiments.run_longmemeval_nested import (
    NestedExperimentConfig,
    NestedLongMemEvalRunner,
    _load_evaluation,
)
from experiments.scientific_common import (
    MODEL_ID,
    ROOT,
    append_jsonl,
    canonical_hash,
    git_commit,
    jsonl_rows,
    load_manifest,
    scientific_input_root,
    scientific_output_root,
    to_online_task,
)


class OfflineOnlyModel:
    def chat_markdown(self, messages, *, temperature):
        raise RuntimeError("equivalence replay must not call a model")


def _copy_cache_records(source: Path, target: Path, cache_keys: set[str]) -> None:
    if not cache_keys:
        return
    source_rows = jsonl_rows(source)
    available = {
        str(row["cache_key"]): row
        for row in source_rows
        if str(row.get("cache_key")) in cache_keys
    }
    if set(available) != cache_keys:
        raise ValueError(f"source cache is missing verified keys: {source}")
    existing = {
        str(row["cache_key"]) for row in jsonl_rows(target)
    }
    for key in sorted(cache_keys):
        if key not in existing:
            append_jsonl(target, available[key])


def _selected_bundles(
    method: str,
    selected_ids: Sequence[str],
    raw_bundles: Sequence[MemoryBundle],
    candidate_bundles: Sequence[MemoryBundle],
) -> tuple[MemoryBundle, ...]:
    raw = {bundle.memory_id: bundle for bundle in raw_bundles}
    candidates = {bundle.memory_id: bundle for bundle in candidate_bundles}
    source = raw if method in {"L0", "L7"} else {**raw, **candidates}
    return tuple(source[memory_id] for memory_id in selected_ids)


def _reader_judge_key_checks(
    *,
    row: Mapping[str, Any],
    task,
    label: Mapping[str, Any],
    bundles: Sequence[MemoryBundle],
    pool,
    config: NestedExperimentConfig,
) -> tuple[bool, bool]:
    brief = build_static_task(task, max_selected_items=config.selected_k)
    reader = ContentCachedReader(
        OfflineOnlyModel(),
        Path("unused-reader-cache.jsonl"),
        model_id=config.model_id,
        temperature=config.temperature,
        max_retries=config.max_parse_retries,
    )
    judge = JudgeRunner(
        OfflineOnlyModel(),
        Path("unused-judge-cache.jsonl"),
        temperature=config.temperature,
        max_parse_retries=config.max_parse_retries,
        judge_id=f"{config.model_id}:fixed-markdown-judge",
    )
    reader_matches = []
    judge_matches = []
    for method, value in row["methods"].items():
        selected = _selected_bundles(
            method,
            value["selected_memory_ids"],
            bundles,
            pool.candidates,
        )
        reader_key, _, _ = reader._key(brief, selected)
        reader_matches.append(reader_key == value["reader"]["cache_key"])
        judge_key = judge._cache_key(
            {
                "question": task.question,
                "reference_answer": str(label["answer"]),
                "predicted_answer": str(value["reader"]["answer"]),
            }
        )
        judge_matches.append(judge_key == value["judge"]["cache_key"])
    return all(reader_matches), all(judge_matches)


def _replayed_row(
    source: Mapping[str, Any],
    *,
    commit: str,
    config_hash: str,
    config_payload: Mapping[str, Any],
    pool,
    embedding_cache: Mapping[str, Any],
    checks: Mapping[str, bool],
    previous_successful_task: str | None,
) -> dict[str, Any]:
    value = copy.deepcopy(dict(source))
    value.update(
        {
            "git_commit": commit,
            "config_hash": config_hash,
            "config": dict(config_payload),
            "candidate_pool_hash": canonical_hash(pool.to_dict()),
            "candidate_pool": pool.to_dict(),
            "embedding_cache": dict(embedding_cache),
            "api_usage": [],
            "source_api_usage": list(source.get("api_usage", ())),
            "elapsed_seconds": 0.0,
            "previous_successful_task": previous_successful_task,
            "registration": {
                "mode": "cache_replay",
                "equivalence_verified": True,
                "source_git_commit": source["git_commit"],
                "source_config_hash": source["config_hash"],
                "checks": dict(checks),
            },
        }
    )
    return value


def replay(source_commit: str) -> tuple[int, int]:
    manifest, _, output_name = load_manifest("development")
    commit = git_commit(require_clean=True)
    if source_commit == commit:
        raise ValueError("source and target commits must differ")
    source_root = scientific_output_root(source_commit, output_name)
    target_root = scientific_output_root(commit, output_name)
    source_rows = jsonl_rows(source_root / "results.jsonl")
    if not source_rows:
        raise FileNotFoundError("source run contains no completed results")
    if any(row.get("git_commit") != source_commit for row in source_rows):
        raise ValueError("source results contain another commit")

    input_root = scientific_input_root(manifest, "development")
    online_values = json.loads(
        (input_root / "online.json").read_text(encoding="utf-8")
    )
    by_id = {value["task_id"]: value for value in online_values}
    tasks = [to_online_task(by_id[task_id]) for task_id in manifest["ids"]]
    task_by_id = {task.task_id: task for task in tasks}
    evaluation_loader = _load_evaluation(input_root / "evaluation.json")

    from transformers import AutoTokenizer

    config = NestedExperimentConfig()
    tokenizer = AutoTokenizer.from_pretrained(
        config.tokenizer_model_id, use_fast=True
    )
    runner = NestedLongMemEvalRunner(
        manifest=manifest,
        commit=commit,
        output_root=target_root,
        online_tasks=tasks,
        evaluation_loader=evaluation_loader,
        embedder=lambda texts: (_ for _ in ()).throw(
            RuntimeError("equivalence replay attempted an embedding API call")
        ),
        tokenizer=tokenizer,
        model_factory=lambda task_id, role: OfflineOnlyModel(),
        config=config,
        report_path=ROOT / "reports" / "LongMemEval_经验选择结果.md",
    )
    target_results = target_root / "results.jsonl"
    existing = {row["task_id"]: row for row in jsonl_rows(target_results)}
    verified = 0
    rerun = 0
    last_success = next(reversed(existing), None)
    for source_row in source_rows:
        task_id = str(source_row["task_id"])
        if task_id in existing:
            if existing[task_id].get("registration", {}).get(
                "equivalence_verified"
            ) is not True:
                raise ValueError(f"target result is not a verified replay: {task_id}")
            last_success = task_id
            verified += 1
            continue
        task = task_by_id[task_id]
        bundles = RawTurnMemoryBackend().build(task)
        chunked = RawTurnChunker(tokenizer).chunk(bundles)
        chunks_single = len(chunked.chunks) == len(bundles)
        history_hash = RawTurnMemoryBackend.history_hash(bundles)
        old_turn_key = str(source_row["embedding_cache"]["turn_cache_key"])
        text_hashes_match = old_turn_key.startswith(f"{history_hash}/")
        prompt_versions_match = (
            source_row["config"]["prompt_versions"]
            == runner.config_payload["prompt_versions"]
        )
        methods_match = set(source_row["methods"]) == {
            "L0",
            "L1",
            "L3",
            "L4",
            "L5",
            "L6",
            "L7",
        }
        checks = {
            "text_hashes": text_hashes_match,
            "chunk_counts": chunks_single,
            "methods_and_prompt_versions": methods_match
            and prompt_versions_match,
            "candidate_pool_hash": False,
            "reader_cache_keys": False,
            "judge_cache_keys": False,
        }
        if all(checks[key] for key in ("text_hashes", "chunk_counts", "methods_and_prompt_versions")):
            legacy_turns = runner.embedding_cache.turns(
                bundles,
                model=config.embedding_model_id,
                embedder=lambda texts: (_ for _ in ()).throw(
                    RuntimeError("missing legacy turn embedding cache")
                ),
            )
            legacy_query = runner.embedding_cache.query(
                task.task_id,
                task.question,
                model=config.embedding_model_id,
                embedder=lambda texts: (_ for _ in ()).throw(
                    RuntimeError("missing legacy query embedding cache")
                ),
            )
            for chunk, vector in zip(
                chunked.chunks, legacy_turns.vectors, strict=True
            ):
                runner.embedding_cache.seed_text(
                    chunk.text,
                    vector,
                    model=config.embedding_model_id,
                    preprocessing_version=config.raw_turn_preprocessing_version,
                )
            runner.embedding_cache.seed_text(
                task.question,
                legacy_query.vectors[0],
                model=config.embedding_model_id,
                preprocessing_version="raw-turn-query-v1",
            )
            pool, embedding_cache, prompt_bundles = runner._candidate_pool(
                task, bundles, persist=False
            )
            checks["candidate_pool_hash"] = (
                canonical_hash(pool.to_dict())
                == source_row["candidate_pool_hash"]
            )
            reader_ok, judge_ok = _reader_judge_key_checks(
                row=source_row,
                task=task,
                label=evaluation_loader(task_id),
                bundles=prompt_bundles,
                pool=pool,
                config=config,
            )
            checks["reader_cache_keys"] = reader_ok
            checks["judge_cache_keys"] = judge_ok

        if not all(checks.values()):
            append_jsonl(
                target_root / "equivalence.jsonl",
                {
                    "task_id": task_id,
                    "source_git_commit": source_commit,
                    "target_git_commit": commit,
                    "checks": checks,
                    "equivalence_verified": False,
                },
            )
            rerun += 1
            continue

        pool, embedding_cache, prompt_bundles = runner._candidate_pool(
            task, bundles, persist=True
        )

        reader_keys = {
            value["reader"]["cache_key"]
            for value in source_row["methods"].values()
        }
        judge_keys = {
            value["judge"]["cache_key"]
            for value in source_row["methods"].values()
        }
        _copy_cache_records(
            source_root / "cache" / "reader_results.jsonl",
            target_root / "cache" / "reader_results.jsonl",
            reader_keys,
        )
        _copy_cache_records(
            source_root / "cache" / "judge_results.jsonl",
            target_root / "cache" / "judge_results.jsonl",
            judge_keys,
        )
        replayed = _replayed_row(
            source_row,
            commit=commit,
            config_hash=runner.config_hash,
            config_payload=runner.config_payload,
            pool=pool,
            embedding_cache=embedding_cache,
            checks=checks,
            previous_successful_task=last_success,
        )
        append_jsonl(target_results, replayed)
        append_jsonl(
            target_root / "equivalence.jsonl",
            {
                "task_id": task_id,
                "source_git_commit": source_commit,
                "target_git_commit": commit,
                "checks": checks,
                "equivalence_verified": True,
            },
        )
        last_success = task_id
        verified += 1
        write_report(
            output_roots=(("development", target_root, len(tasks)),),
            report_path=ROOT / "reports" / "LongMemEval_经验选择结果.md",
        )
    return verified, rerun


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-commit", required=True)
    args = parser.parse_args()
    verified, rerun = replay(args.source_commit)
    print(
        json.dumps(
            {"equivalence_verified": verified, "requires_rerun": rerun},
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
