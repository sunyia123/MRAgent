from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.agent import Agent
from common import config
from data.embed_rewrite import embed_sample
from experiments.longmemeval_formal_common import (
    append_jsonl,
    config_hash,
    jsonl_rows,
    load_scope,
    load_online_values,
)
from llm.controller import LLM
from memory.controller import MemoryController
from memory.system import MemorySystem


def _session_sample(task: dict) -> dict[str, str]:
    sample = {}
    for session in task["sessions"]:
        lines = [f"time:{session.get('date') or ''}".strip()]
        lines.extend(
            f"dia_id:{turn['turn_id']} {turn['role']}:{turn['content']}"
            for turn in session["turns"]
        )
        sample[f"session_{session['session_index']}"] = "\n".join(lines)
    return sample


def _validate_cache(path: Path, expected: int, stage: str) -> None:
    rows = jsonl_rows(path)
    if len(rows) != expected:
        raise ValueError(f"{stage} cache has {len(rows)} rows; expected {expected}: {path}")
    if stage == "rewrite":
        valid = all(
            isinstance(row, dict)
            and len(row) == 1
            and isinstance(next(iter(row.values())), dict)
            and isinstance(next(iter(row.values())).get("sentence"), list)
            for row in rows
        )
    else:
        valid = all(
            row is None
            or (isinstance(row, dict) and isinstance(row.get("sentence"), list))
            for row in rows
        )
    if not valid:
        raise ValueError(f"invalid {stage} cache: {path}")


def run(split: str) -> None:
    manifest, commit, output_root = load_scope(split)
    tasks = load_online_values(manifest, output_root)
    preprocess_root = output_root / "shared_preprocess"
    progress_path = preprocess_root / "progress.jsonl"
    completed_path = preprocess_root / "completed_steps.jsonl"
    usage_path = preprocess_root / "usage.jsonl"
    completed = {
        (row["task_id"], row["stage"])
        for row in jsonl_rows(completed_path)
    }
    frozen_hash = config_hash(commit, manifest, "shared_preprocess")
    last_successful_task = None
    config.dataset = config.DATASET = "LM"
    config.LM_TURN_POLICY = "full"
    config.LM_REWRITE_BATCH = 1

    for task in tasks:
        task_id = task["task_id"]
        sample = _session_sample(task)
        task_root = preprocess_root / task_id
        task_root.mkdir(parents=True, exist_ok=True)
        rewrite_path = task_root / "rewrite.jsonl"
        keyword_path = task_root / "keyword.jsonl"
        embedding_path = task_root / "embedding.pkl"
        expected = len(sample)
        llm = LLM(
            usage_log_path=str(usage_path),
            usage_role="shared_preprocess_rewrite",
            usage_task_id=f"shared_preprocess:{task_id}",
        )
        memory = MemorySystem()
        agent = Agent(llm, memory, MemoryController(memory, llm))
        try:
            if (task_id, "rewrite") not in completed:
                llm.set_usage_context(
                    role="shared_preprocess_rewrite",
                    task_id=f"shared_preprocess:{task_id}",
                )
                done = len(jsonl_rows(rewrite_path))
                if done > expected:
                    raise ValueError("rewrite cache exceeds frozen session count")
                if done < expected:
                    agent.rewrite_sample(
                        sample, str(rewrite_path), session_id_ref=done + 1
                    )
                _validate_cache(rewrite_path, expected, "rewrite")
                row = {
                    "task_id": task_id,
                    "stage": "rewrite",
                    "git_commit": commit,
                    "config_hash": frozen_hash,
                }
                append_jsonl(completed_path, row)
                append_jsonl(progress_path, {"event": "stage_complete", **row})
                completed.add((task_id, "rewrite"))

            if (task_id, "keyword") not in completed:
                llm.set_usage_context(
                    role="shared_preprocess_keyword",
                    task_id=f"shared_preprocess:{task_id}",
                )
                done = len(jsonl_rows(keyword_path))
                if done > expected:
                    raise ValueError("keyword cache exceeds frozen session count")
                if done < expected:
                    agent.extract_keyword_sample(
                        str(keyword_path), str(rewrite_path), done
                    )
                _validate_cache(keyword_path, expected, "keyword")
                row = {
                    "task_id": task_id,
                    "stage": "keyword",
                    "git_commit": commit,
                    "config_hash": frozen_hash,
                }
                append_jsonl(completed_path, row)
                append_jsonl(progress_path, {"event": "stage_complete", **row})
                completed.add((task_id, "keyword"))

            if (task_id, "embedding") not in completed:
                os.environ["P3_EMBEDDING_USAGE_LOG_PATH"] = str(usage_path)
                os.environ["P3_EMBEDDING_TASK_ID"] = f"shared_preprocess:{task_id}"
                if not embedding_path.exists():
                    embed_sample(
                        [{"question": task["question"]}],
                        str(rewrite_path),
                        str(embedding_path),
                    )
                if not embedding_path.is_file() or embedding_path.stat().st_size == 0:
                    raise ValueError("embedding artifact is empty")
                row = {
                    "task_id": task_id,
                    "stage": "embedding",
                    "git_commit": commit,
                    "config_hash": frozen_hash,
                }
                append_jsonl(completed_path, row)
                append_jsonl(progress_path, {"event": "stage_complete", **row})
                completed.add((task_id, "embedding"))
            last_successful_task = task_id
        except Exception as error:
            append_jsonl(
                progress_path,
                {
                    "event": "failure",
                    "task_id": task_id,
                    "error_type": type(error).__name__,
                    "error": str(error),
                    "git_commit": commit,
                    "config_hash": frozen_hash,
                    "last_successful_task": last_successful_task,
                },
            )
            raise


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("development", "main_test"), required=True)
    args, _ = parser.parse_known_args()
    run(args.split)


if __name__ == "__main__":
    main()
