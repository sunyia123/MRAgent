from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Mapping

from experience_control.core.models import OnlineTask


ROOT = Path(__file__).resolve().parents[1]
MODEL_ID = "deepseek-ai/DeepSeek-V4-Flash"
EMBEDDING_MODEL_ID = "BAAI/bge-m3"
FORMAL_CONDITIONS = {
    "D0": "L0",
    "D1": "L1",
    "D2": "L2",
    "D3": "L3",
    "D4": "L4",
    "D5": "L5",
    "D6": "L6",
}
FORBIDDEN_ONLINE_KEYS = {
    "answer",
    "answer_session_ids",
    "category",
    "evidence",
    "gold",
    "judge",
    "question_type",
}


def append_jsonl(path: Path, value: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as output:
        output.write(json.dumps(dict(value), ensure_ascii=False, sort_keys=True) + "\n")
        output.flush()


def jsonl_rows(path: Path) -> tuple[dict, ...]:
    if not path.exists():
        return ()
    return tuple(
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    )


def assert_online_only(value: object, path: str = "online") -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            normalized = str(key).casefold().replace("-", "_")
            if normalized in FORBIDDEN_ONLINE_KEYS or any(
                token in normalized
                for token in ("answer", "evidence", "judge", "gold")
            ):
                raise ValueError(f"forbidden online field at {path}: {key}")
            assert_online_only(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            assert_online_only(child, f"{path}[{index}]")


def git_commit(*, require_clean: bool) -> str:
    if require_clean:
        status = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        if status.strip():
            raise RuntimeError("formal experiments require a clean committed worktree")
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def load_scope(
    split: str, *, require_clean: bool = True
) -> tuple[dict, str, Path]:
    scopes = {
        "development": ("longmemeval_dev_60.json", "dev60", 60),
        "main_test": ("longmemeval_test_440.json", "test440", 440),
    }
    if split not in scopes:
        raise ValueError("split must be development or main_test")
    commit = git_commit(require_clean=require_clean)
    manifest_name, output_name, expected_count = scopes[split]
    manifest_path = ROOT / "manifests" / manifest_name
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    boundary = manifest.get("freeze_boundary", {})
    valid_development = (
        split == "development"
        and manifest.get("split") == "development"
        and manifest.get("status") == "frozen"
        and boundary.get("development_only") is True
    )
    valid_main_test = (
        split == "main_test"
        and manifest.get("split") == "main_test"
        and manifest.get("status") == "frozen_unseen"
        and boundary.get("unseen_main_test") is True
        and boundary.get("allowed_for_prompt_or_threshold_tuning") is False
    )
    if (
        manifest.get("dataset") != "LongMemEval"
        or not (valid_development or valid_main_test)
        or len(manifest.get("ids", ())) != expected_count
    ):
        raise ValueError(f"formal run requires frozen LongMemEval {output_name}")
    output_root = ROOT / "runs" / "formal" / "longmemeval" / commit / output_name
    if split == "main_test":
        frozen_path = output_root.parent / "frozen_configuration.json"
        if not frozen_path.is_file():
            raise RuntimeError(
                "main test requires the configuration frozen after complete dev-60"
            )
        frozen = json.loads(frozen_path.read_text(encoding="utf-8"))
        if (
            frozen.get("status") != "frozen_after_complete_dev60"
            or frozen.get("git_commit") != commit
        ):
            raise ValueError("main-test configuration belongs to another commit")
    return manifest, commit, output_root


def load_online_values(
    manifest: Mapping[str, object], output_root: Path
) -> list[dict]:
    path = output_root / "inputs" / "online.json"
    values = json.loads(path.read_text(encoding="utf-8"))
    assert_online_only(values)
    by_id = {value["task_id"]: value for value in values}
    ids = list(manifest["ids"])
    if set(by_id) != set(ids):
        raise ValueError("online-only input does not exactly match frozen manifest")
    return [by_id[task_id] for task_id in ids]


def to_online_task(value: Mapping[str, object]) -> OnlineTask:
    return OnlineTask(
        task_id=str(value["task_id"]),
        conversation_id=str(value["conversation_id"]),
        question=str(value["question"]),
        temporal_anchor=value.get("temporal_anchor"),
        sessions=tuple(value.get("sessions", ())),
    )


def config_hash(commit: str, manifest: Mapping[str, object], stage: str) -> str:
    payload = {
        "git_commit": commit,
        "manifest": manifest,
        "stage": stage,
        "model": MODEL_ID,
        "temperature": 0.1,
        "embedding_model": EMBEDDING_MODEL_ID,
        "lm_turn_policy": "full",
        "candidate_k": 12,
        "max_selected_items": 4,
        "max_selected_tokens": 2048,
        "max_pair_checks": 6,
        "prompt_version": "upstream@7441506",
    }
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def formal_run_metadata(
    commit: str, manifest: Mapping[str, object], split: str
) -> dict[str, object]:
    return {
        "formal_protocol": "longmemeval-l0-l6-v1",
        "git_commit": commit,
        "split": split,
        "model": MODEL_ID,
        "temperature": 0.1,
        "embedding_model": EMBEDDING_MODEL_ID,
        "candidate_k": 12,
        "config_hash": config_hash(commit, manifest, "controls"),
    }
