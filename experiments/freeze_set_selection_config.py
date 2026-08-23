from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Mapping

from experiments.run_longmemeval_set_selection import (
    PROMPT_VERSIONS,
    SetSelectionExperimentConfig,
    output_root_for,
)
from experiments.scientific_common import (
    canonical_hash,
    git_commit,
    jsonl_rows,
    load_manifest,
)


def freeze_configuration(
    *, manifest: Mapping[str, Any], commit: str, development_root: Path
) -> Path:
    rows = jsonl_rows(development_root / "results.jsonl")
    expected_ids = tuple(str(value) for value in manifest["ids"])
    completed_ids = tuple(str(row.get("task_id")) for row in rows)
    if (
        len(completed_ids) != len(expected_ids)
        or len(set(completed_ids)) != len(completed_ids)
        or set(completed_ids) != set(expected_ids)
    ):
        raise RuntimeError("all 60 development tasks must complete exactly once")
    if any(
        row.get("status") != "complete"
        or row.get("git_commit") != commit
        or row.get("protocol") != "longmemeval-set-selection-v1"
        for row in rows
    ):
        raise ValueError("development results are not one formal set-selection run")
    config_hashes = {row.get("config_hash") for row in rows}
    configurations = {
        json.dumps(row.get("config"), ensure_ascii=False, sort_keys=True)
        for row in rows
    }
    if len(config_hashes) != 1 or len(configurations) != 1:
        raise ValueError("development results mix configurations")
    expected_config = SetSelectionExperimentConfig().to_dict()
    config_payload = rows[0]["config"]
    if config_payload.get("config") != expected_config:
        raise ValueError("development configuration differs from executable defaults")
    value = {
        "status": "frozen_after_complete_dev60",
        "git_commit": commit,
        "development_result_count": len(rows),
        "development_config_hash": rows[0]["config_hash"],
        "development_results_hash": canonical_hash(rows),
        "config": expected_config,
        "prompt_versions": PROMPT_VERSIONS,
        "manifest_hash": config_payload["manifest_hash"],
    }
    path = development_root.parent / "frozen_configuration.json"
    payload = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") != payload:
        raise FileExistsError(f"refusing to overwrite frozen configuration: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(payload, encoding="utf-8", newline="\n")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Freeze the completed LongMemEval development configuration."
    )
    parser.parse_args()
    manifest, _, output_name = load_manifest("development")
    commit = git_commit(require_clean=True)
    freeze_configuration(
        manifest=manifest,
        commit=commit,
        development_root=output_root_for(commit, output_name),
    )


if __name__ == "__main__":
    main()
