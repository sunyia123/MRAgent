from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from experiments.run_longmemeval_nested import NestedExperimentConfig
from experiments.scientific_common import (
    git_commit,
    jsonl_rows,
    load_manifest,
    scientific_output_root,
)


def freeze_configuration(
    *,
    manifest: Mapping[str, Any],
    commit: str,
    development_root: Path,
) -> Path:
    rows = jsonl_rows(development_root / "results.jsonl")
    expected_ids = list(manifest["ids"])
    completed_ids = [str(row.get("task_id")) for row in rows]
    if (
        len(completed_ids) != len(expected_ids)
        or len(set(completed_ids)) != len(completed_ids)
        or set(completed_ids) != set(expected_ids)
    ):
        raise RuntimeError("all 60 development tasks must complete exactly once")
    if any(
        row.get("status") != "complete" or row.get("git_commit") != commit
        for row in rows
    ):
        raise ValueError("development results do not belong to one complete commit")
    config_hashes = {row.get("config_hash") for row in rows}
    configurations = {
        json.dumps(row.get("config"), ensure_ascii=False, sort_keys=True)
        for row in rows
    }
    if len(config_hashes) != 1 or len(configurations) != 1:
        raise ValueError("development results mix configurations")
    config_payload = rows[0]["config"]
    expected_config = NestedExperimentConfig().to_dict()
    if config_payload.get("config") != expected_config:
        raise ValueError("development configuration differs from the executable default")
    value = {
        "status": "frozen_after_complete_dev60",
        "git_commit": commit,
        "development_result_count": len(rows),
        "development_config_hash": rows[0]["config_hash"],
        "config": expected_config,
        "prompt_versions": config_payload["prompt_versions"],
        "manifest_hash": config_payload["manifest_hash"],
    }
    path = development_root.parent / "frozen_configuration.json"
    payload = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") != payload:
        raise FileExistsError(f"refusing to overwrite frozen configuration: {path}")
    path.write_text(payload, encoding="utf-8", newline="\n")
    return path


def main() -> None:
    manifest, _, output_name = load_manifest("development")
    commit = git_commit(require_clean=True)
    freeze_configuration(
        manifest=manifest,
        commit=commit,
        development_root=scientific_output_root(commit, output_name),
    )


if __name__ == "__main__":
    main()
