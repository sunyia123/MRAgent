from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.agent import Agent
from common import config
from llm.controller import LLM
from memory.controller import MemoryController
from memory.system import MemorySystem
from run import get_conv_embeddings
from experience_control.core.config import PROMPT_VERSIONS
from experience_control.storage.candidate_pool_store import CandidatePoolStore


FORBIDDEN_ONLINE_FIELDS = {
    "answer",
    "answer_session_ids",
    "category",
    "evidence",
    "gold",
    "gold_answer",
    "has_answer",
    "judge",
    "judge_result",
    "judge_score",
    "llm_judge",
    "llm_score",
    "official_evidence",
    "question_type",
}


def _assert_online_only(value: object, path: str = "task") -> None:
    if isinstance(value, dict):
        forbidden = FORBIDDEN_ONLINE_FIELDS.intersection(value)
        if forbidden:
            names = ", ".join(sorted(forbidden))
            raise ValueError(f"forbidden online fields at {path}: {names}")
        for key, child in value.items():
            _assert_online_only(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _assert_online_only(child, f"{path}[{index}]")


def main() -> None:
    online_path = Path("runs") / "p0" / "input" / f"online_{config.dataset}.json"
    online_tasks = json.loads(online_path.read_text(encoding="utf-8"))
    _assert_online_only(online_tasks)
    task = next(
        task
        for task in online_tasks
        if Path(
            config.rewrite_template.format(
                dataset=config.dataset, sample_id=task["conversation_id"]
            )
        ).exists()
    )
    sample_id = task["conversation_id"]
    rewrite_path = config.rewrite_template.format(
        dataset=config.dataset, sample_id=sample_id
    )
    keyword_path = config.keyword_template.format(
        dataset=config.dataset, sample_id=sample_id
    )
    embedding_path = config.embedding_template.format(
        dataset=config.dataset, sample_id=sample_id
    )
    embeddings, question_embeddings, topic_ids, topic_embeddings = get_conv_embeddings(
        embedding_path
    )

    llm = LLM()
    memory = MemorySystem()
    controller = MemoryController(memory, llm)
    agent = Agent(llm, memory, controller)
    raw_text = {
        f"D{session['session_index']}": {
            turn["turn_id"]: f"{turn['role']}:{turn['content']}"
            for turn in session["turns"]
        }
        for session in task["sessions"]
    }
    agent.store_raw_text(raw_text, embeddings, topic_ids, topic_embeddings)
    agent.store_keyword(keyword_path, rewrite_path)

    question = task["question"]
    question_date = task.get("temporal_anchor")
    pool = agent.retrieve_candidate_events(
        question, question_embeddings[0], question_date, candidate_k=12
    )
    root = Path("runs") / "p2" / config.dataset
    pool_path = (
        Path("runs") / "candidate_pools" / config.dataset / f"{pool.task_id}.json"
    )
    pool_store = CandidatePoolStore()
    pool_store.freeze(pool_path, pool)
    frozen_pool = pool_store.load(pool_path)
    if not frozen_pool.candidates:
        raise RuntimeError("candidate retrieval returned an empty frozen pool")
    untraceable = [
        bundle.memory_id
        for bundle in frozen_pool.candidates
        if not bundle.source_turn_ids or not bundle.source_texts
    ]
    if untraceable:
        raise RuntimeError(f"candidate bundles lack raw-turn provenance: {untraceable}")
    reader_result = agent.answer_with_selected_bundles(
        question, frozen_pool.candidates[:4], question_date=question_date
    )
    root.mkdir(parents=True, exist_ok=True)
    (root / "reader_result.json").write_text(
        json.dumps(
            {
                "sample_id": sample_id,
                "task_id": pool.task_id,
                "answer": reader_result.answer,
                "cited_memory_ids": reader_result.cited_memory_ids,
                "rationale": reader_result.rationale,
                "raw_response": reader_result.raw_response,
                "candidate_pool_path": str(pool_path),
                "prompt_versions": PROMPT_VERSIONS,
                "selected_bundle_ids": [
                    bundle.memory_id for bundle in frozen_pool.candidates[:4]
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
