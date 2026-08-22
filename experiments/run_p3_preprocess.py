from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Iterable


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.agent import Agent
from common import config
from data.embed_rewrite import embed_sample
from llm.controller import LLM
from memory.controller import MemoryController
from memory.system import MemorySystem


FORBIDDEN_ONLINE_KEYS = {
    "answer",
    "answer_session_ids",
    "category",
    "evidence",
    "gold",
    "judge",
    "question_type",
}


def _assert_online_only(value: object, path: str = "online") -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            normalized = str(key).casefold().replace("-", "_")
            if normalized in FORBIDDEN_ONLINE_KEYS or any(
                token in normalized for token in ("answer", "evidence", "judge", "gold")
            ):
                raise ValueError(f"forbidden online field at {path}: {key}")
            _assert_online_only(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _assert_online_only(child, f"{path}[{index}]")


def _append(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as output:
        output.write(json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n")
        output.flush()


def _jsonl_rows(path: Path) -> tuple[object, ...]:
    if not path.exists():
        return ()
    return tuple(
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    )


def _validate_cache(path: Path, expected: int, stage: str) -> None:
    rows = _jsonl_rows(path)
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


def _session_sample(tasks: list[dict]) -> dict[str, str]:
    sessions = tasks[0]["sessions"]
    if any(task["sessions"] != sessions for task in tasks[1:]):
        raise ValueError("tasks in one preprocessing unit must share identical sessions")
    sample = {}
    for session in sessions:
        lines = [f"time:{session.get('date') or ''}".strip()]
        lines.extend(
            f"dia_id:{turn['turn_id']} {turn['role']}:{turn['content']}"
            for turn in session["turns"]
        )
        sample[f"session_{session['session_index']}"] = "\n".join(lines)
    return sample


def _units(dataset: str, manifest: dict, tasks: list[dict]) -> list[tuple[str, list[dict]]]:
    by_id = {task["task_id"]: task for task in tasks}
    missing = set(manifest["ids"]) - set(by_id)
    if missing:
        raise ValueError(f"online input is missing frozen tasks: {sorted(missing)}")
    if dataset == "longmemeval":
        return [(task_id, [by_id[task_id]]) for task_id in manifest["ids"]]
    selected = [by_id[task_id] for task_id in manifest["ids"]]
    units = []
    for conversation_id in manifest["conversations"]:
        questions = [
            task for task in selected if task["conversation_id"] == conversation_id
        ]
        units.append((conversation_id, questions))
    return units


def _config_hash(manifest: dict, dataset: str) -> str:
    value = {
        "manifest": manifest,
        "dataset": dataset,
        "model": "deepseek-ai/DeepSeek-V4-Flash",
        "temperature": 0.1,
        "embedding_model": "BAAI/bge-m3",
        "lm_turn_policy": "full",
        "lm_batch": 1,
        "prompt_version": "upstream@7441506",
    }
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def run(dataset: str) -> None:
    if dataset == "longmemeval":
        manifest_path = ROOT / "manifests" / "p3_stage1_longmemeval.json"
        online_path = ROOT / "runs" / "p3" / "input" / "longmemeval_dev60_online.json"
        config.dataset = config.DATASET = "LM"
    else:
        manifest_path = ROOT / "manifests" / "p3_stage1_locomo.json"
        online_path = ROOT / "runs" / "p3" / "input" / "locomo_dev2_online.json"
        config.dataset = config.DATASET = "locomo"
    config.LM_TURN_POLICY = "full"
    config.LM_REWRITE_BATCH = 1

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    boundary = manifest.get("freeze_boundary", {})
    if (
        manifest.get("status") != "frozen"
        or manifest.get("split") != "development"
        or boundary.get("development_only") is not True
        or boundary.get("main_test_allowed") is not False
    ):
        raise ValueError("P3 preprocessing accepts only a frozen development-only manifest")
    tasks = json.loads(online_path.read_text(encoding="utf-8"))
    _assert_online_only(tasks)
    units = _units(dataset, manifest, tasks)

    output_root = ROOT / "runs" / "p3" / "phase1" / "preprocess" / dataset
    progress_path = output_root / "progress.jsonl"
    completed_path = output_root / "completed_steps.jsonl"
    usage_path = output_root / "usage.jsonl"
    completed = {
        (row["unit_id"], row["stage"])
        for row in _jsonl_rows(completed_path)
        if isinstance(row, dict)
    }
    config_hash = _config_hash(manifest, dataset)
    last_successful_unit = None

    for unit_id, unit_tasks in units:
        sample = _session_sample(unit_tasks)
        unit_root = output_root / unit_id
        unit_root.mkdir(parents=True, exist_ok=True)
        rewrite_path = unit_root / "rewrite.jsonl"
        keyword_path = unit_root / "keyword.jsonl"
        embedding_path = unit_root / "embedding.pkl"
        expected = len(sample)
        llm = LLM(
            usage_log_path=str(usage_path),
            usage_role="rewrite",
            usage_task_id=unit_id,
        )
        memory = MemorySystem()
        agent = Agent(llm, memory, MemoryController(memory, llm))
        try:
            if (unit_id, "rewrite") not in completed:
                llm.set_usage_context(role="rewrite", task_id=unit_id)
                done = len(_jsonl_rows(rewrite_path))
                if done > expected:
                    raise ValueError("rewrite cache exceeds frozen session count")
                if done < expected:
                    agent.rewrite_sample(sample, str(rewrite_path), session_id_ref=done + 1)
                _validate_cache(rewrite_path, expected, "rewrite")
                row = {"unit_id": unit_id, "stage": "rewrite", "config_hash": config_hash}
                _append(completed_path, row)
                _append(progress_path, {"event": "stage_complete", **row})

            if (unit_id, "keyword") not in completed:
                llm.set_usage_context(role="keyword", task_id=unit_id)
                done = len(_jsonl_rows(keyword_path))
                if done > expected:
                    raise ValueError("keyword cache exceeds frozen session count")
                if done < expected:
                    agent.extract_keyword_sample(str(keyword_path), str(rewrite_path), done)
                _validate_cache(keyword_path, expected, "keyword")
                row = {"unit_id": unit_id, "stage": "keyword", "config_hash": config_hash}
                _append(completed_path, row)
                _append(progress_path, {"event": "stage_complete", **row})

            if (unit_id, "embedding") not in completed:
                if not embedding_path.exists():
                    embed_sample(
                        [{"question": task["question"]} for task in unit_tasks],
                        str(rewrite_path),
                        str(embedding_path),
                    )
                if not embedding_path.is_file() or embedding_path.stat().st_size == 0:
                    raise ValueError("embedding artifact is empty")
                row = {"unit_id": unit_id, "stage": "embedding", "config_hash": config_hash}
                _append(completed_path, row)
                _append(progress_path, {"event": "stage_complete", **row})
            last_successful_unit = unit_id
        except Exception as error:
            _append(
                progress_path,
                {
                    "event": "failure",
                    "unit_id": unit_id,
                    "error_type": type(error).__name__,
                    "error": str(error),
                    "config_hash": config_hash,
                    "last_successful_unit": last_successful_unit,
                },
            )
            raise


def main(argv: Iterable[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--p3-dataset", choices=("longmemeval", "locomo"), required=True)
    args, _ = parser.parse_known_args(argv)
    run(args.p3_dataset)


if __name__ == "__main__":
    main()
