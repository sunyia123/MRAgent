from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experience_control.core.models import CandidatePool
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
    "reference_answer",
    "turn_evidence",
}


def _normalized_key(value: object) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(value).casefold()).strip("_")


def assert_online_only(value: object, path: str = "online") -> None:
    """Reject evaluation-only keys at any depth of an online artifact."""
    if isinstance(value, Mapping):
        for key, child in value.items():
            normalized = _normalized_key(key)
            if normalized in FORBIDDEN_ONLINE_FIELDS or normalized.startswith("judge_"):
                raise ValueError(f"forbidden online field at {path}: {key}")
            assert_online_only(child, f"{path}.{key}")
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            assert_online_only(child, f"{path}[{index}]")


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_development_inputs(
    manifest_path: Path, online_tasks_path: Path
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    manifest = _load_json(manifest_path)
    if not isinstance(manifest, dict):
        raise ValueError("development manifest must be a JSON object")
    partition = _normalized_key(manifest.get("partition", manifest.get("split", "")))
    if partition in {"test", "main_test", "testing"} or "test" in partition:
        raise ValueError("refusing to use partition=test for candidate freezing")
    if partition not in {"dev", "development"}:
        raise ValueError("candidate freezing requires an explicit development manifest")
    if manifest.get("status") != "frozen":
        raise ValueError("development manifest must have status=frozen")
    manifest_ids = manifest.get("ids")
    if not isinstance(manifest_ids, list) or not manifest_ids:
        raise ValueError("development manifest must contain non-empty ids")
    if any(not isinstance(item, str) or not item for item in manifest_ids):
        raise ValueError("development manifest ids must be non-empty strings")
    if len(set(manifest_ids)) != len(manifest_ids):
        raise ValueError("development manifest ids must be unique")

    online_tasks = _load_json(online_tasks_path)
    if not isinstance(online_tasks, list) or not online_tasks:
        raise ValueError("online-only task artifact must be a non-empty JSON array")
    assert_online_only(online_tasks)
    task_ids: set[str] = set()
    covered_manifest_ids: set[str] = set()
    allowed_manifest_ids = set(manifest_ids)
    for task in online_tasks:
        if not isinstance(task, dict):
            raise ValueError("every online task must be a JSON object")
        task_id = task.get("task_id")
        conversation_id = task.get("conversation_id")
        question = task.get("question")
        if not isinstance(task_id, str) or not task_id or task_id in task_ids:
            raise ValueError("online task_id values must be non-empty and unique")
        if not isinstance(question, str) or not question:
            raise ValueError(f"online task {task_id} has no question")
        manifest_id = (
            task_id
            if task_id in allowed_manifest_ids
            else conversation_id
            if conversation_id in allowed_manifest_ids
            else None
        )
        if manifest_id is None:
            raise ValueError(f"online task is outside the development manifest: {task_id}")
        task_ids.add(task_id)
        covered_manifest_ids.add(manifest_id)
    missing = allowed_manifest_ids.difference(covered_manifest_ids)
    if missing:
        raise ValueError(f"development manifest has no online tasks for: {sorted(missing)}")
    return manifest, online_tasks


def expected_pool_task_id(task: Mapping[str, Any]) -> str:
    material = f"{task['question']}\n{task.get('temporal_anchor') or ''}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:16]


def _load_generated_pools(directory: Path) -> list[tuple[Path, dict[str, Any], CandidatePool]]:
    pools: list[tuple[Path, dict[str, Any], CandidatePool]] = []
    for path in sorted(directory.rglob("*.json")):
        raw = _load_json(path)
        if not isinstance(raw, dict) or not {"task_id", "candidate_k", "candidates"}.issubset(raw):
            continue
        assert_online_only(raw, f"candidate_pool[{path.name}]")
        pool = CandidatePool.from_dict(raw)
        if not pool.candidates:
            raise ValueError(f"generated candidate pool is empty: {path}")
        pools.append((path, raw, pool))
    if not pools:
        raise ValueError(f"no generated candidate pools found under {directory}")
    return pools


def _pool_matches_task(
    path: Path, raw: Mapping[str, Any], pool: CandidatePool, task: Mapping[str, Any]
) -> bool:
    explicit_id = raw.get("online_task_id") or raw.get("source_task_id")
    if explicit_id is not None:
        return explicit_id == task["task_id"]
    identifiers = {
        str(task["task_id"]),
        str(task.get("conversation_id") or ""),
        expected_pool_task_id(task),
    }
    return pool.task_id in identifiers or path.stem in identifiers


def map_pools_to_tasks(
    online_tasks: list[dict[str, Any]],
    pools: list[tuple[Path, dict[str, Any], CandidatePool]],
) -> dict[str, tuple[Path, dict[str, Any], CandidatePool]]:
    mapped: dict[str, tuple[Path, dict[str, Any], CandidatePool]] = {}
    used_paths: set[Path] = set()
    for task in online_tasks:
        matches = [item for item in pools if _pool_matches_task(*item, task)]
        if len(matches) != 1:
            raise ValueError(
                f"expected one generated candidate pool for {task['task_id']}, found {len(matches)}"
            )
        path, raw, pool = matches[0]
        if path in used_paths:
            raise ValueError(f"generated candidate pool maps to multiple tasks: {path}")
        mapped[task["task_id"]] = (path, raw, pool)
        used_paths.add(path)
    unused = [str(path) for path, _, _ in pools if path not in used_paths]
    if unused:
        raise ValueError(f"generated candidate pools are outside the dev tasks: {unused}")
    return mapped


def freeze_candidate_pools(
    manifest_path: Path,
    online_tasks_path: Path,
    generated_pool_dir: Path,
    output_dir: Path,
    *,
    candidate_k: int | None = None,
) -> dict[str, Any]:
    manifest, online_tasks = load_development_inputs(manifest_path, online_tasks_path)
    mapped = map_pools_to_tasks(online_tasks, _load_generated_pools(generated_pool_dir))
    store = CandidatePoolStore()
    records = []
    for task in online_tasks:
        source_path, _, generated = mapped[task["task_id"]]
        freeze_k = generated.candidate_k if candidate_k is None else candidate_k
        if freeze_k <= 0:
            raise ValueError("candidate_k must be positive")
        frozen = CandidatePool(
            task_id=generated.task_id,
            candidates=generated.candidates[:freeze_k],
            candidate_k=freeze_k,
            retrieval_policy=generated.retrieval_policy,
            source_commit=generated.source_commit,
        )
        target = output_dir / f"{frozen.task_id}.json"
        store.freeze(target, frozen)
        records.append(
            {
                "online_task_id": task["task_id"],
                "conversation_id": task.get("conversation_id"),
                "pool_task_id": frozen.task_id,
                "source_path": str(source_path),
                "frozen_path": str(target),
                "generated_candidate_count": len(generated.candidates),
                "frozen_candidate_count": len(frozen.candidates),
                "candidate_k": freeze_k,
            }
        )
    return {
        "dataset": manifest.get("dataset"),
        "partition": "development",
        "task_count": len(records),
        "tasks": records,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Freeze already-generated development candidate pools without model calls."
    )
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--online-tasks", type=Path, required=True)
    parser.add_argument("--generated-pools", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--candidate-k", type=int)
    args = parser.parse_args()
    result = freeze_candidate_pools(
        args.manifest,
        args.online_tasks,
        args.generated_pools,
        args.output,
        candidate_k=args.candidate_k,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
