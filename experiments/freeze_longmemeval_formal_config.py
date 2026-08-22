from __future__ import annotations

import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.longmemeval_formal_common import (
    FORMAL_CONDITIONS,
    config_hash,
    jsonl_rows,
    load_scope,
)


def run() -> Path:
    manifest, commit, dev_root = load_scope("development")
    complete_path = dev_root / "controls" / "complete.json"
    complete = json.loads(complete_path.read_text(encoding="utf-8"))
    if complete.get("status") != "complete" or complete.get("git_commit") != commit:
        raise ValueError("development controls are not complete for the current commit")

    rows = jsonl_rows(dev_root / "controls" / "raw.jsonl")
    online = [row for row in rows if row.get("phase") == "online"]
    offline = [row for row in rows if row.get("phase") == "offline_evaluation"]
    expected = len(manifest["ids"])
    for condition in FORMAL_CONDITIONS.values():
        if sum(row.get("condition_id") == condition for row in online) != expected:
            raise ValueError(f"development online results are incomplete for {condition}")
        if sum(row.get("condition_id") == condition for row in offline) != expected:
            raise ValueError(f"development evaluation is incomplete for {condition}")

    prompt_versions = {json.dumps(row["prompt_versions"], sort_keys=True) for row in online}
    if len(prompt_versions) != 1:
        raise ValueError("development results contain multiple Prompt configurations")
    budget_by_condition = {
        condition: next(
            row["budget_signature"]
            for row in online
            if row["condition_id"] == condition
        )
        for condition in FORMAL_CONDITIONS.values()
    }
    frozen = {
        "status": "frozen_after_complete_dev60",
        "git_commit": commit,
        "source_split": "development",
        "source_task_count": expected,
        "conditions": list(FORMAL_CONDITIONS.values()),
        "model": "deepseek-ai/DeepSeek-V4-Flash",
        "temperature": 0.1,
        "embedding_model": "BAAI/bge-m3",
        "candidate_k": 12,
        "prompt_versions": json.loads(next(iter(prompt_versions))),
        "budget_by_condition": budget_by_condition,
        "pair_trigger_rule": {
            "pending_combination_top_k": 4,
            "maximum_pair_checks": 6,
            "only_pending_combination_candidates": True,
        },
        "formal_config_hash": config_hash(commit, manifest, "controls"),
    }
    path = dev_root.parent / "frozen_configuration.json"
    payload = json.dumps(frozen, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if path.exists():
        if path.read_text(encoding="utf-8") != payload:
            raise FileExistsError("frozen LongMemEval configuration differs")
        return path
    path.write_text(payload, encoding="utf-8", newline="\n")
    return path


if __name__ == "__main__":
    print(run())
