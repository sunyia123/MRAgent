from __future__ import annotations

import argparse
import copy
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any, Mapping, Sequence

from adapters.context.longmemeval import LongMemEvalContextAdapter
from experience_control.context import ContextBuilder
from experience_control.reporting.task_artifacts import atomic_json
from experiments.run_longmemeval_contextual_set import (
    PROMPT_VERSIONS,
    PROTOCOL,
)
from experiments.scientific_common import (
    ROOT,
    append_jsonl,
    canonical_hash,
    git_commit,
    jsonl_rows,
    load_manifest,
    longmemeval_formal_output_root,
    scientific_input_root,
    to_online_task,
)


ALLOWED_REPAIR_DIFFS = {
    "experience_control/feedback/review_parser.py",
    "experience_control/feedback/leakage_sanitizer.py",
    "experience_control/feedback/set_rule_proposer.py",
    "experience_control/prompts/locale.py",
    "experience_control/retrieval/raw_turn_chunker.py",
    "experience_control/selection/contextual_set_verifier.py",
    "experience_control/selection/contextual_set_selector.py",
    "experience_control/selection/set_parser.py",
    "experiments/replay_longmemeval_contextual_equivalent.py",
    "experiments/scientific_common.py",
    "experiments/run_longmemeval_contextual_set.py",
    "experiments/run_longmemeval_nested.py",
    "experiments/run_relation_attribution.py",
    "llm/controller.py",
    "llm/embeddings.py",
    "llm/siliconflow_key_router.py",
    "tests/test_contextual_selection.py",
    "tests/test_contextual_feedback.py",
    "tests/test_contextual_experiment_scaffolds.py",
    "tests/test_replay_longmemeval_contextual_equivalent.py",
    "tests/test_scientific_common.py",
    "tests/test_run_longmemeval_nested.py",
    "tests/test_simplified_retrieval.py",
    "tests/test_siliconflow_key_router.py",
}
EXPECTED_METHODS = {
    "contextual_set",
    "contextual_verified",
    "equal_call_relation_blind",
    "hybrid_top2",
    "hybrid_top4",
    "no_history",
    "official_evidence",
    "relation_blind_batch",
    "set_without_context",
    "token_matched_prefix",
}


def _changed_paths(source_commit: str, target_commit: str) -> set[str]:
    output = subprocess.run(
        ["git", "diff", "--name-only", f"{source_commit}..{target_commit}"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    ).stdout
    return {line.replace("\\", "/") for line in output.splitlines() if line.strip()}


def _cache_rows_by_key(path: Path) -> dict[str, dict[str, Any]]:
    return {
        str(row["cache_key"]): row
        for row in jsonl_rows(path)
        if row.get("cache_key")
    }


def _method_cache_keys(row: Mapping[str, Any], field: str) -> set[str]:
    return {
        str(value[field]["cache_key"])
        for value in row["methods"].values()
        if value.get(field, {}).get("cache_key")
    }


def _copy_cache_records(
    source_path: Path,
    target_path: Path,
    keys: set[str],
    *,
    source_commit: str,
) -> None:
    source = _cache_rows_by_key(source_path)
    if not keys.issubset(source):
        raise ValueError(f"source cache is missing verified records: {source_path}")
    existing = set(_cache_rows_by_key(target_path))
    for key in sorted(keys - existing):
        append_jsonl(
            target_path,
            {
                **source[key],
                "cache_replay": True,
                "equivalence_verified": True,
                "source_git_commit": source_commit,
            },
        )


def _copy_failed_task_markdown_cache(
    source_root: Path,
    target_root: Path,
    questions: Sequence[str],
    *,
    source_commit: str,
    retry_prompt_versions_by_question: Mapping[str, set[str]] | None = None,
) -> int:
    target_path = target_root / "raw_trace.jsonl"
    existing = {str(row["cache_key"]) for row in jsonl_rows(target_path)}
    copied = 0
    retry_prompt_versions_by_question = retry_prompt_versions_by_question or {}
    for row in jsonl_rows(source_root / "raw_trace.jsonl"):
        messages = json.dumps(row.get("messages", ()), ensure_ascii=False)
        if not any(question in messages for question in questions):
            continue
        if any(
            question in messages
            and str(row.get("prompt_version")) in prompt_versions
            for question, prompt_versions in retry_prompt_versions_by_question.items()
        ):
            continue
        key = str(row["cache_key"])
        if key in existing:
            continue
        append_jsonl(
            target_path,
            {
                **row,
                "cache_replay": True,
                "equivalence_verified": True,
                "source_git_commit": source_commit,
            },
        )
        existing.add(key)
        copied += 1
    return copied


def _row_checks(
    row: Mapping[str, Any],
    *,
    source_commit: str,
    source_config_hash: str,
    context_hash: str,
    reader_cache_keys: set[str],
    judge_cache_keys: set[str],
    source_task_root: Path,
) -> dict[str, bool]:
    contextual = row["methods"]["contextual_set"]
    verified = row["methods"]["contextual_verified"]
    base_ids = set(contextual["selected_memory_ids"])
    final_ids = set(verified["selected_memory_ids"])
    result = verified["selection_trace"]["result"]
    return {
        "source_commit_and_config": (
            row.get("git_commit") == source_commit
            and row.get("config_hash") == source_config_hash
            and row.get("protocol") == PROTOCOL
        ),
        "context_hash": row.get("context_hash") == context_hash,
        "candidate_pool_hash": (
            row.get("candidate_pool_hash")
            == canonical_hash(row.get("candidate_pool"))
        ),
        "methods_and_prompt_versions": (
            set(row.get("methods", {})) == EXPECTED_METHODS
            and row.get("config", {}).get("prompt_versions") == PROMPT_VERSIONS
        ),
        "verification_diff": (
            set(result.get("removed_memory_ids", ())) == base_ids - final_ids
            and set(result.get("added_memory_ids", ())) == final_ids - base_ids
        ),
        "reader_cache_keys": _method_cache_keys(row, "reader").issubset(
            reader_cache_keys
        ),
        "judge_cache_keys": _method_cache_keys(row, "judge").issubset(
            judge_cache_keys
        ),
        "task_artifacts": (
            source_task_root.is_dir()
            and json.loads(
                (source_task_root / "status.json").read_text(encoding="utf-8")
            ).get("status")
            == "complete"
        ),
    }


def _copy_task_artifacts(
    source_root: Path,
    target_root: Path,
    *,
    task_id: str,
    target_commit: str,
    target_config: Mapping[str, Any],
    target_config_hash: str,
    source_commit: str,
    checks: Mapping[str, bool],
) -> None:
    source_task = source_root / "tasks" / task_id
    target_task = target_root / "tasks" / task_id
    if target_task.exists():
        raise FileExistsError(f"target task artifacts already exist: {target_task}")
    shutil.copytree(source_task, target_task)
    (target_task / "git_commit.txt").write_text(
        target_commit + "\n", encoding="utf-8", newline="\n"
    )
    (target_task / "config_hash.txt").write_text(
        target_config_hash + "\n", encoding="utf-8", newline="\n"
    )
    atomic_json(target_task / "config.json", target_config)
    registration = {
        "mode": "cache_replay",
        "equivalence_verified": True,
        "source_git_commit": source_commit,
        "target_git_commit": target_commit,
        "checks": dict(checks),
    }
    atomic_json(target_task / "registration.json", registration)
    atomic_json(
        target_task / "status.json",
        {"status": "complete", "task_id": task_id, "registration": registration},
    )

    for directory, suffix in (
        ("candidate_pools", ".json"),
        ("chunk_provenance", ".json"),
    ):
        source = source_root / directory / f"{task_id}{suffix}"
        target = target_root / directory / f"{task_id}{suffix}"
        if source.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)


def replay(source_commit: str, *, split: str = "development") -> dict[str, int]:
    target_commit = git_commit(require_clean=True)
    if source_commit == target_commit:
        raise ValueError("source and target commits must differ")
    changed = _changed_paths(source_commit, target_commit)
    unexpected = changed - ALLOWED_REPAIR_DIFFS
    if unexpected:
        raise ValueError(f"repair commit changes experiment behavior: {sorted(unexpected)}")

    manifest, _, output_name = load_manifest(split)
    source_root = longmemeval_formal_output_root(source_commit, output_name)
    target_root = longmemeval_formal_output_root(target_commit, output_name)
    source_rows = jsonl_rows(source_root / "results.jsonl")
    if not source_rows:
        raise FileNotFoundError("source run contains no completed rows")
    if len({str(row["task_id"]) for row in source_rows}) != len(source_rows):
        raise ValueError("source run contains duplicate completed tasks")

    source_config_hashes = {str(row["config_hash"]) for row in source_rows}
    source_configs = {
        canonical_hash(row["config"]): row["config"] for row in source_rows
    }
    if len(source_config_hashes) != 1 or len(source_configs) != 1:
        raise ValueError("source rows mix configurations")
    source_config_hash = next(iter(source_config_hashes))
    source_config = copy.deepcopy(next(iter(source_configs.values())))
    if source_config.get("git_commit") != source_commit:
        raise ValueError("source configuration commit is inconsistent")
    target_config = copy.deepcopy(source_config)
    target_config["git_commit"] = target_commit
    target_config_hash = canonical_hash(target_config)

    input_root = scientific_input_root(manifest, split)
    online_values = json.loads((input_root / "online.json").read_text(encoding="utf-8"))
    tasks = {value["task_id"]: to_online_task(value) for value in online_values}
    context_builder = ContextBuilder(LongMemEvalContextAdapter())
    reader_cache = set(
        _cache_rows_by_key(source_root / "cache" / "reader_results.jsonl")
    )
    judge_cache = set(
        _cache_rows_by_key(source_root / "cache" / "judge_results.jsonl")
    )
    target_existing = {
        str(row["task_id"]): row for row in jsonl_rows(target_root / "results.jsonl")
    }
    registered = 0
    already_registered = 0
    last_success = next(reversed(target_existing), None)
    for source_row in source_rows:
        task_id = str(source_row["task_id"])
        if task_id in target_existing:
            registration = target_existing[task_id].get("registration", {})
            if registration.get("equivalence_verified") is not True:
                raise ValueError(f"target row is not an equivalence replay: {task_id}")
            already_registered += 1
            last_success = task_id
            continue
        task = tasks[task_id]
        context_hash = context_builder.build(task).context_hash()
        source_task = source_root / "tasks" / task_id
        checks = _row_checks(
            source_row,
            source_commit=source_commit,
            source_config_hash=source_config_hash,
            context_hash=context_hash,
            reader_cache_keys=reader_cache,
            judge_cache_keys=judge_cache,
            source_task_root=source_task,
        )
        if not all(checks.values()):
            append_jsonl(
                target_root / "equivalence.jsonl",
                {
                    "task_id": task_id,
                    "source_git_commit": source_commit,
                    "target_git_commit": target_commit,
                    "equivalence_verified": False,
                    "checks": checks,
                },
            )
            continue

        value = copy.deepcopy(source_row)
        value.update(
            {
                "git_commit": target_commit,
                "config_hash": target_config_hash,
                "config": target_config,
                "previous_successful_task": last_success,
                "registration": {
                    "mode": "cache_replay",
                    "equivalence_verified": True,
                    "source_git_commit": source_commit,
                    "source_config_hash": source_config_hash,
                    "checks": checks,
                },
            }
        )
        append_jsonl(target_root / "results.jsonl", value)
        append_jsonl(
            target_root / "equivalence.jsonl",
            {
                "task_id": task_id,
                "source_git_commit": source_commit,
                "target_git_commit": target_commit,
                "equivalence_verified": True,
                "checks": checks,
            },
        )
        _copy_task_artifacts(
            source_root,
            target_root,
            task_id=task_id,
            target_commit=target_commit,
            target_config=target_config,
            target_config_hash=target_config_hash,
            source_commit=source_commit,
            checks=checks,
        )
        _copy_cache_records(
            source_root / "cache" / "reader_results.jsonl",
            target_root / "cache" / "reader_results.jsonl",
            _method_cache_keys(source_row, "reader"),
            source_commit=source_commit,
        )
        _copy_cache_records(
            source_root / "cache" / "judge_results.jsonl",
            target_root / "cache" / "judge_results.jsonl",
            _method_cache_keys(source_row, "judge"),
            source_commit=source_commit,
        )
        registered += 1
        last_success = task_id

    completed_ids = {str(row["task_id"]) for row in source_rows}
    failed_ids = {
        str(row["task_id"])
        for row in jsonl_rows(source_root / "failures.jsonl")
        if str(row.get("task_id")) not in completed_ids
    }
    failed_rows = {
        str(row["task_id"]): row
        for row in jsonl_rows(source_root / "failures.jsonl")
        if str(row.get("task_id")) in failed_ids
    }
    retry_prompt_versions_by_question = {
        tasks[task_id].question: {"contextual-set-verifier-v2"}
        for task_id, failure in failed_rows.items()
        if "removed/added sections do not match" in str(failure.get("error", ""))
    }
    copied_markdown = _copy_failed_task_markdown_cache(
        source_root,
        target_root,
        [tasks[task_id].question for task_id in sorted(failed_ids)],
        source_commit=source_commit,
        retry_prompt_versions_by_question=retry_prompt_versions_by_question,
    )
    atomic_json(
        target_root / "equivalence_summary.json",
        {
            "source_git_commit": source_commit,
            "target_git_commit": target_commit,
            "registered": registered,
            "already_registered": already_registered,
            "requires_rerun": len(manifest["ids"]) - registered - already_registered,
            "failed_task_markdown_cache_records": copied_markdown,
            "changed_paths": sorted(changed),
        },
    )
    return {
        "registered": registered,
        "already_registered": already_registered,
        "requires_rerun": len(manifest["ids"]) - registered - already_registered,
        "failed_task_markdown_cache_records": copied_markdown,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-commit", required=True)
    parser.add_argument(
        "--split", choices=("development", "main_test"), default="development"
    )
    args = parser.parse_args()
    print(
        json.dumps(
            replay(args.source_commit, split=args.split),
            ensure_ascii=False,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
