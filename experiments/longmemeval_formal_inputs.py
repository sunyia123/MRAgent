from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapters.datasets.longmemeval import LongMemEvalAdapter
from experiments.longmemeval_formal_common import (
    assert_online_only,
    load_scope,
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_immutable(path: Path, value: Any) -> None:
    payload = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    if path.exists():
        if path.read_text(encoding="utf-8") != payload:
            raise FileExistsError(f"formal input differs from existing artifact: {path}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(payload, encoding="utf-8", newline="\n")


def run(split: str) -> None:
    manifest, commit, output_root = load_scope(split)
    source_path = ROOT / str(manifest["source"]["path"])
    if _sha256(source_path) != manifest["source"]["sha256"]:
        raise ValueError("official LongMemEval source hash differs from frozen manifest")

    ids = list(manifest["ids"])
    expected_ids = set(ids)
    adapter = LongMemEvalAdapter(source_path, turn_policy="full")
    online_by_id = {
        task.task_id: asdict(task) for task in adapter.online_tasks(expected_ids)
    }
    eval_by_id = adapter.eval_labels(expected_ids)
    if set(online_by_id) != expected_ids or set(eval_by_id) != expected_ids:
        raise ValueError("official source does not exactly cover the frozen manifest")
    online = [online_by_id[task_id] for task_id in ids]
    evaluation = {task_id: eval_by_id[task_id] for task_id in ids}
    assert_online_only(online)

    input_root = output_root / "inputs"
    _write_immutable(input_root / "online.json", online)
    _write_immutable(input_root / "evaluation.json", evaluation)
    _write_immutable(
        input_root / "metadata.json",
        {
            "git_commit": commit,
            "split": split,
            "manifest_ids": ids,
            "source_sha256": manifest["source"]["sha256"],
            "turn_policy": "full",
            "online_eval_process_boundary": True,
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("development", "main_test"), required=True)
    args = parser.parse_args()
    run(args.split)


if __name__ == "__main__":
    main()
