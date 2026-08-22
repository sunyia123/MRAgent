from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.agent import Agent
from common import config
from experience_control.storage.candidate_pool_store import CandidatePoolStore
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
from run import get_conv_embeddings


def _raw_text(task: dict) -> dict[str, dict[str, str]]:
    return {
        f"D{session['session_index']}": {
            turn["turn_id"]: f"{turn['role']}:{turn['content']}"
            for turn in session["turns"]
        }
        for session in task["sessions"]
    }


def _load_agent(
    task: dict, preprocess_root: Path, usage_path: Path
) -> tuple[Agent, object]:
    task_id = task["task_id"]
    task_root = preprocess_root / task_id
    rewrite_path = task_root / "rewrite.jsonl"
    keyword_path = task_root / "keyword.jsonl"
    embedding_path = task_root / "embedding.pkl"
    for path in (rewrite_path, keyword_path, embedding_path):
        if not path.is_file():
            raise FileNotFoundError(f"preprocessing artifact is missing: {path}")
    embeddings, question_embeddings, topic_ids, topic_embeddings = get_conv_embeddings(
        str(embedding_path)
    )
    if len(question_embeddings) != 1:
        raise ValueError("formal LongMemEval task must have one question embedding")
    llm = LLM(
        usage_log_path=str(usage_path),
        usage_role="shared_candidate_pool",
        usage_task_id=f"shared_candidate_pool:{task_id}",
    )
    memory = MemorySystem()
    agent = Agent(llm, memory, MemoryController(memory, llm))
    agent.store_raw_text(
        _raw_text(task), embeddings, topic_ids, topic_embeddings
    )
    agent.store_keyword(str(keyword_path), str(rewrite_path))
    return agent, question_embeddings[0]


def _freeze_fullturn(
    path: Path,
    tasks: dict[str, dict],
    commit: str,
    hash_: str,
    split: str,
) -> None:
    value = {
        "status": "frozen",
        "split": split,
        "development_only": split == "development",
        "unseen_main_test": split == "main_test",
        "turn_policy": "full",
        "selection_policy": "mragent-fixed-fusion-top4-v1",
        "git_commit": commit,
        "config_hash": hash_,
        "tasks": tasks,
    }
    payload = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if path.exists():
        if path.read_text(encoding="utf-8") != payload:
            raise FileExistsError(f"frozen full-turn artifact differs: {path}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(payload, encoding="utf-8")


def run(split: str) -> None:
    manifest, commit, output_root = load_scope(split)
    tasks = load_online_values(manifest, output_root)
    preprocess_root = output_root / "shared_preprocess"
    candidate_root = output_root / "shared_candidates"
    pool_root = candidate_root / "pools"
    index_path = candidate_root / "pool_index.jsonl"
    trace_path = candidate_root / "ranking_traces.jsonl"
    usage_path = candidate_root / "usage.jsonl"
    completed = {row["task_id"]: row for row in jsonl_rows(index_path)}
    pool_store = CandidatePoolStore()
    fullturn_tasks: dict[str, dict] = {}
    frozen_hash = config_hash(commit, manifest, "shared_candidates")
    config.dataset = config.DATASET = "LM"
    config.LM_TURN_POLICY = "full"
    config.LM_REWRITE_BATCH = 1

    for task in tasks:
        task_id = task["task_id"]
        cached = completed.get(task_id)
        try:
            if cached is not None:
                if cached["git_commit"] != commit or cached["config_hash"] != frozen_hash:
                    raise ValueError("candidate cache belongs to another commit or config")
                pool = pool_store.load(pool_root / cached["pool_file"])
            else:
                agent, question_embedding = _load_agent(
                    task, preprocess_root, usage_path
                )
                pool = agent.retrieve_candidate_events(
                    task["question"],
                    question_embedding,
                    task.get("temporal_anchor"),
                    candidate_k=12,
                )
                if not pool.candidates:
                    raise RuntimeError(f"candidate pool is empty for {task_id}")
                pool_file = f"{pool.task_id}.json"
                pool_store.freeze(pool_root / pool_file, pool)
                append_jsonl(
                    trace_path,
                    {
                        "task_id": task_id,
                        "pool_task_id": pool.task_id,
                        "git_commit": commit,
                        "config_hash": frozen_hash,
                        "trace": list(agent.last_candidate_trace),
                    },
                )
                cached = {
                    "task_id": task_id,
                    "pool_task_id": pool.task_id,
                    "pool_file": pool_file,
                    "candidate_count": len(pool.candidates),
                    "git_commit": commit,
                    "config_hash": frozen_hash,
                }
                append_jsonl(index_path, cached)
                completed[task_id] = cached
            fullturn_tasks[task_id] = {
                "selected_memory_ids": [
                    bundle.memory_id for bundle in pool.candidates[:4]
                ]
            }
        except Exception as error:
            append_jsonl(
                candidate_root / "progress.jsonl",
                {
                    "event": "failure",
                    "task_id": task_id,
                    "error_type": type(error).__name__,
                    "error": str(error),
                    "git_commit": commit,
                    "config_hash": frozen_hash,
                },
            )
            raise

    _freeze_fullturn(
        candidate_root / "frozen_fullturn.json",
        fullturn_tasks,
        commit,
        frozen_hash,
        split,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("development", "main_test"), required=True)
    args, _ = parser.parse_known_args()
    run(args.split)


if __name__ == "__main__":
    main()
