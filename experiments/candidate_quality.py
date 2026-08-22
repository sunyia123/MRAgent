from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experience_control.core.models import CandidatePool, MemoryBundle
from experience_control.storage.candidate_pool_store import CandidatePoolStore
from experiments.freeze_candidate_pools import (
    _load_generated_pools,
    _load_json,
    load_development_inputs,
    map_pools_to_tasks,
)


def _turn_ids(bundles: Sequence[MemoryBundle]) -> set[str]:
    return {turn_id for bundle in bundles for turn_id in bundle.source_turn_ids}


def _session_ids(turn_ids: set[str]) -> set[str]:
    return {turn_id.split(":", 1)[0] for turn_id in turn_ids}


def _evidence_turn_ids(
    task: Mapping[str, Any], eval_entry: Mapping[str, Any]
) -> tuple[str, ...]:
    direct = eval_entry.get("evidence")
    if direct is not None:
        if not isinstance(direct, list) or any(not isinstance(item, str) for item in direct):
            raise ValueError(f"eval evidence must be a list of turn IDs for {task['task_id']}")
        return tuple(dict.fromkeys(item for item in direct if item))

    turn_evidence = eval_entry.get("turn_evidence", [])
    if not isinstance(turn_evidence, list):
        raise ValueError(f"turn_evidence must be a list for {task['task_id']}")
    session_indexes = {
        str(session.get("session_id")): session.get("session_index")
        for session in task.get("sessions", [])
    }
    result = []
    for item in turn_evidence:
        if not isinstance(item, dict):
            raise ValueError(f"turn_evidence items must be objects for {task['task_id']}")
        if isinstance(item.get("turn_id"), str):
            result.append(item["turn_id"])
            continue
        session_index = session_indexes.get(str(item.get("session_id")))
        turn_index = item.get("turn_index")
        if session_index is None or not isinstance(turn_index, int):
            raise ValueError(
                f"cannot map eval-only turn evidence into the online task: {item}"
            )
        result.append(f"D{session_index}:{turn_index}")
    return tuple(dict.fromkeys(result))


def _eval_entries(value: object) -> dict[str, Mapping[str, Any]]:
    if isinstance(value, dict):
        if any(not isinstance(item, dict) for item in value.values()):
            raise ValueError("eval-only evidence mapping values must be objects")
        return value
    if isinstance(value, list):
        result = {}
        for item in value:
            if not isinstance(item, dict) or not isinstance(item.get("task_id"), str):
                raise ValueError("eval-only evidence rows must contain task_id")
            result[item["task_id"]] = item
        return result
    raise ValueError("eval-only evidence must be an object or array")


def _duplicate_count(pool: CandidatePool) -> int:
    seen: set[tuple[str, ...]] = set()
    duplicates = 0
    for bundle in pool.candidates:
        signature = tuple(sorted(set(bundle.source_turn_ids))) or (bundle.memory_id,)
        if signature in seen:
            duplicates += 1
        else:
            seen.add(signature)
    return duplicates


def _embedding_top_k(pool: CandidatePool, k: int) -> tuple[MemoryBundle, ...]:
    scored = [
        (index, bundle)
        for index, bundle in enumerate(pool.candidates)
        if "embedding" in bundle.retrieval_scores
    ]
    scored.sort(
        key=lambda item: (-float(item[1].retrieval_scores["embedding"]), item[0])
    )
    return tuple(bundle for _, bundle in scored[:k])


def _trace_candidates(raw: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    candidates = raw.get("ranked_candidates", raw.get("candidates", []))
    return [item for item in candidates if isinstance(item, dict)]


def classify_candidate_miss(
    evidence_turn_ids: set[str],
    frozen_pool: CandidatePool,
    generated_raw: Mapping[str, Any],
) -> dict[str, Any]:
    if evidence_turn_ids.intersection(_turn_ids(frozen_pool.candidates)):
        return {"stage": "none", "reason": "evidence is present in the frozen pool"}

    ranked = _trace_candidates(generated_raw)
    evidence_ranks = [
        rank
        for rank, candidate in enumerate(ranked, start=1)
        if evidence_turn_ids.intersection(candidate.get("source_turn_ids", []))
    ]
    if evidence_ranks:
        fusion_rank = min(evidence_ranks)
        if fusion_rank > frozen_pool.candidate_k:
            return {
                "stage": "ranking_failure",
                "reason": "rewrite and aggregation succeeded, but target fusion rank exceeds candidate_k",
                "rewrite": "success",
                "aggregation": "success",
                "fusion_rank": fusion_rank,
                "ranked_candidate_count": len(ranked),
                "candidate_k": frozen_pool.candidate_k,
            }
        return {
            "stage": "freeze_integrity_failure",
            "reason": "target is inside the generated cutoff but absent from the frozen pool",
            "fusion_rank": fusion_rank,
            "candidate_k": frozen_pool.candidate_k,
        }

    rewrite_turn_ids = set(generated_raw.get("rewrite_turn_ids", []))
    if rewrite_turn_ids:
        if evidence_turn_ids.intersection(rewrite_turn_ids):
            return {
                "stage": "aggregation_failure",
                "reason": "target exists after rewrite but is absent from aggregated candidates",
                "rewrite": "success",
                "aggregation": "failure",
            }
        return {
            "stage": "rewrite_failure",
            "reason": "target is absent from the explicit rewrite trace",
            "rewrite": "failure",
            "aggregation": "not_reached",
        }
    return {
        "stage": "undetermined",
        "reason": "frozen pool misses evidence and no complete pre-cutoff trace was provided",
    }


def _load_frozen_pools(
    directory: Path,
    online_tasks: list[dict[str, Any]],
    expected_pool_ids: Mapping[str, str] | None = None,
) -> dict[str, tuple[Path, dict[str, Any], CandidatePool]]:
    store = CandidatePoolStore()
    raw_pools = _load_generated_pools(directory)
    if expected_pool_ids is None:
        mapped = map_pools_to_tasks(online_tasks, raw_pools)
    else:
        by_pool_id: dict[str, tuple[Path, dict[str, Any], CandidatePool]] = {}
        for item in raw_pools:
            pool_id = item[2].task_id
            if pool_id in by_pool_id:
                raise ValueError(f"duplicate frozen pool task_id: {pool_id}")
            by_pool_id[pool_id] = item
        mapped = {}
        for task in online_tasks:
            pool_id = expected_pool_ids[task["task_id"]]
            if pool_id not in by_pool_id:
                raise ValueError(f"missing frozen candidate pool: {pool_id}")
            mapped[task["task_id"]] = by_pool_id[pool_id]
        if len(mapped) != len(raw_pools):
            raise ValueError("frozen candidate pools are outside the dev tasks")
    return {
        task_id: (path, raw, store.load(path))
        for task_id, (path, raw, _) in mapped.items()
    }


def analyze_candidate_quality(
    manifest_path: Path,
    online_tasks_path: Path,
    frozen_pool_dir: Path,
    eval_evidence_path: Path,
    *,
    hit_k: int | None = None,
    similarity_k: int = 4,
    generated_pool_dir: Path | None = None,
) -> dict[str, Any]:
    manifest, online_tasks = load_development_inputs(manifest_path, online_tasks_path)
    generated = (
        map_pools_to_tasks(online_tasks, _load_generated_pools(generated_pool_dir))
        if generated_pool_dir is not None
        else None
    )
    expected_pool_ids = (
        {task_id: item[2].task_id for task_id, item in generated.items()}
        if generated is not None
        else None
    )
    frozen = _load_frozen_pools(frozen_pool_dir, online_tasks, expected_pool_ids)
    eval_entries = _eval_entries(_load_json(eval_evidence_path))
    expected_eval_ids = {task["task_id"] for task in online_tasks}
    if set(eval_entries) != expected_eval_ids:
        missing = sorted(expected_eval_ids.difference(eval_entries))
        extra = sorted(set(eval_entries).difference(expected_eval_ids))
        raise ValueError(f"eval-only evidence task mismatch; missing={missing}, extra={extra}")

    generated = generated or frozen
    task_rows = []
    totals = {
        "evidence_tasks": 0,
        "hit_tasks": 0,
        "complete_tasks": 0,
        "evidence_turns": 0,
        "hit_turns": 0,
        "evidence_sessions": 0,
        "hit_sessions": 0,
        "bundles": 0,
        "duplicate_bundles": 0,
        "recoverable_tasks": 0,
    }
    for task in online_tasks:
        task_id = task["task_id"]
        frozen_path, _, pool = frozen[task_id]
        _, generated_raw, generated_pool = generated[task_id]
        evidence_turns = set(_evidence_turn_ids(task, eval_entries[task_id]))
        evidence_sessions = _session_ids(evidence_turns)
        k = pool.candidate_k if hit_k is None else hit_k
        if k <= 0 or similarity_k <= 0:
            raise ValueError("hit_k and similarity_k must be positive")
        top_k_bundles = pool.candidates[:k]
        found_turns = evidence_turns.intersection(_turn_ids(top_k_bundles))
        found_sessions = evidence_sessions.intersection(
            _session_ids(_turn_ids(top_k_bundles))
        )
        similarity_turns = _turn_ids(
            _embedding_top_k(generated_pool, similarity_k)
        )
        hit = bool(found_turns)
        complete = bool(evidence_turns) and found_turns == evidence_turns
        similarity_hit = bool(evidence_turns.intersection(similarity_turns))
        recoverable = hit and not similarity_hit
        duplicates = _duplicate_count(pool)
        miss = classify_candidate_miss(evidence_turns, pool, generated_raw)
        task_rows.append(
            {
                "task_id": task_id,
                "conversation_id": task.get("conversation_id"),
                "pool_task_id": pool.task_id,
                "frozen_pool_path": str(frozen_path),
                "candidate_count": len(pool.candidates),
                "hit_k": k,
                "hit_at_k": hit,
                "turn_evidence_count": len(evidence_turns),
                "turn_hit_count": len(found_turns),
                "turn_recall": len(found_turns) / len(evidence_turns)
                if evidence_turns
                else None,
                "session_evidence_count": len(evidence_sessions),
                "session_hit_count": len(found_sessions),
                "session_recall": len(found_sessions) / len(evidence_sessions)
                if evidence_sessions
                else None,
                "complete_evidence_coverage": complete,
                "similarity_top_k": similarity_k,
                "similarity_hit": similarity_hit,
                "recoverable_task": recoverable,
                "bundle_duplicate_count": duplicates,
                "bundle_duplicate_rate": duplicates / len(pool.candidates),
                "miss_classification": miss,
            }
        )
        if evidence_turns:
            totals["evidence_tasks"] += 1
            totals["hit_tasks"] += int(hit)
            totals["complete_tasks"] += int(complete)
            totals["evidence_turns"] += len(evidence_turns)
            totals["hit_turns"] += len(found_turns)
            totals["evidence_sessions"] += len(evidence_sessions)
            totals["hit_sessions"] += len(found_sessions)
        totals["bundles"] += len(pool.candidates)
        totals["duplicate_bundles"] += duplicates
        totals["recoverable_tasks"] += int(recoverable)

    evidence_tasks = totals["evidence_tasks"]
    aggregate = {
        "task_count": len(task_rows),
        "evidence_task_count": evidence_tasks,
        "hit_at_k": totals["hit_tasks"] / evidence_tasks if evidence_tasks else None,
        "turn_recall": totals["hit_turns"] / totals["evidence_turns"]
        if totals["evidence_turns"]
        else None,
        "session_recall": totals["hit_sessions"] / totals["evidence_sessions"]
        if totals["evidence_sessions"]
        else None,
        "complete_evidence_coverage": totals["complete_tasks"] / evidence_tasks
        if evidence_tasks
        else None,
        "bundle_duplicate_rate": totals["duplicate_bundles"] / totals["bundles"]
        if totals["bundles"]
        else None,
        "recoverable_task_count": totals["recoverable_tasks"],
    }
    return {
        "dataset": manifest.get("dataset"),
        "partition": "development",
        "aggregate": aggregate,
        "tasks": task_rows,
    }


def write_immutable_report(path: Path, payload: Mapping[str, Any]) -> None:
    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_text(encoding="utf-8") != serialized:
            raise FileExistsError(f"refusing to overwrite candidate quality report: {path}")
        return
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
        tmp.write(serialized)
        temp_path = Path(tmp.name)
    os.replace(temp_path, path)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Audit frozen development candidate pools with separately loaded eval evidence."
    )
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--online-tasks", type=Path, required=True)
    parser.add_argument("--frozen-pools", type=Path, required=True)
    parser.add_argument("--eval-evidence", type=Path, required=True)
    parser.add_argument("--generated-pools", type=Path)
    parser.add_argument("--hit-k", type=int)
    parser.add_argument("--similarity-k", type=int, default=4)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = analyze_candidate_quality(
        args.manifest,
        args.online_tasks,
        args.frozen_pools,
        args.eval_evidence,
        hit_k=args.hit_k,
        similarity_k=args.similarity_k,
        generated_pool_dir=args.generated_pools,
    )
    if args.output:
        write_immutable_report(args.output, report)
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
