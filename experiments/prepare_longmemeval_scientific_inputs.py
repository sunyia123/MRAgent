from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from adapters.datasets.longmemeval import LongMemEvalAdapter
from experiments.scientific_common import (
    ROOT,
    assert_online_only,
    canonical_hash,
    load_manifest,
    scientific_input_root,
    sha256_file,
)


def _write_immutable(path: Path, value: Any) -> None:
    payload = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    if path.exists():
        if path.read_text(encoding="utf-8") != payload:
            raise FileExistsError(f"refusing to overwrite scientific input: {path}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(payload, encoding="utf-8", newline="\n")


def prepare(split: str) -> Path:
    manifest, manifest_path, _ = load_manifest(split)
    source = ROOT / str(manifest["source"]["path"])
    if sha256_file(source) != manifest["source"]["sha256"]:
        raise ValueError("official LongMemEval source differs from frozen manifest")

    ordered_ids = list(manifest["ids"])
    expected_ids = set(ordered_ids)
    adapter = LongMemEvalAdapter(source, turn_policy="full")
    online_by_id = {
        task.task_id: asdict(task) for task in adapter.online_tasks(expected_ids)
    }
    evaluation_by_id = adapter.eval_labels(expected_ids)
    if set(online_by_id) != expected_ids or set(evaluation_by_id) != expected_ids:
        raise ValueError("official source does not exactly cover frozen IDs")
    online = [online_by_id[task_id] for task_id in ordered_ids]
    evaluation = {task_id: evaluation_by_id[task_id] for task_id in ordered_ids}
    assert_online_only(online)

    root = scientific_input_root(manifest, split)
    _write_immutable(root / "online.json", online)
    _write_immutable(root / "evaluation.json", evaluation)
    _write_immutable(
        root / "metadata.json",
        {
            "split": split,
            "manifest_path": manifest_path.relative_to(ROOT).as_posix(),
            "manifest_hash": canonical_hash(manifest),
            "manifest_ids": ordered_ids,
            "source_sha256": manifest["source"]["sha256"],
            "turn_policy": "full",
            "online_evaluation_artifact_boundary": True,
        },
    )
    return root


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("development", "main_test"), required=True)
    args = parser.parse_args()
    prepare(args.split)


if __name__ == "__main__":
    main()

