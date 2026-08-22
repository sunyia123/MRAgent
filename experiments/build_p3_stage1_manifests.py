from __future__ import annotations

import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TYPE_ORDER = (
    "multi-session",
    "temporal-reasoning",
    "knowledge-update",
    "single-session-user",
    "single-session-assistant",
    "single-session-preference",
)
REQUIRED_LONGMEMEVAL_IDS = ("e47becba", "7161e7e2")
LOCOMO_IDS = (
    "conv-26:q1",
    "conv-26:q3",
    "conv-26:q4",
    "conv-26:q83",
    "conv-26:q153",
    "conv-30:q1",
    "conv-30:q3",
    "conv-30:q4",
    "conv-30:q6",
    "conv-30:q80",
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _freeze(path: Path, value: dict) -> None:
    payload = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if path.exists():
        if path.read_text(encoding="utf-8") != payload:
            raise FileExistsError(f"frozen manifest differs: {path}")
        return
    path.write_text(payload, encoding="utf-8")


def build() -> tuple[dict, dict]:
    manifest_root = ROOT / "manifests"
    run_input = ROOT / "runs" / "p3" / "input"
    long_dev_path = manifest_root / "longmemeval_dev_60.json"
    locomo_dev_path = manifest_root / "locomo_dev.json"
    long_eval_path = run_input / "longmemeval_dev60_eval.json"
    long_online_path = run_input / "longmemeval_dev60_online.json"
    locomo_eval_path = run_input / "locomo_dev2_eval.json"

    long_dev = json.loads(long_dev_path.read_text(encoding="utf-8"))
    locomo_dev = json.loads(locomo_dev_path.read_text(encoding="utf-8"))
    long_eval = json.loads(long_eval_path.read_text(encoding="utf-8"))
    long_online = {
        row["task_id"]: row
        for row in json.loads(long_online_path.read_text(encoding="utf-8"))
    }
    locomo_eval = json.loads(locomo_eval_path.read_text(encoding="utf-8"))

    selected_long = []
    for question_type in TYPE_ORDER:
        candidates = [
            task_id
            for task_id in long_dev["ids"]
            if long_eval[task_id]["question_type"] == question_type
        ]
        selected_long.append(
            min(candidates, key=lambda task_id: (len(long_online[task_id]["sessions"]), task_id))
        )
    selected_long.extend(
        task_id
        for task_id in REQUIRED_LONGMEMEVAL_IDS
        if task_id not in selected_long
    )
    if any(task_id not in long_dev["ids"] for task_id in selected_long):
        raise ValueError("stage-1 LongMemEval sample escaped the frozen development set")

    locomo_categories = {locomo_eval[task_id]["category"] for task_id in LOCOMO_IDS}
    if set(LOCOMO_IDS) - set(locomo_eval) or locomo_categories != {1, 2, 3, 4, 5}:
        raise ValueError("stage-1 LoCoMo sample is not a valid five-category subset")
    if {task_id.split(":", 1)[0] for task_id in LOCOMO_IDS} != set(locomo_dev["ids"]):
        raise ValueError("stage-1 LoCoMo sample must cover both development conversations")

    common_boundary = {
        "development_only": True,
        "main_test_allowed": False,
        "purpose": "P3 phase-1 real-behavior and cost validation",
    }
    long_manifest = {
        "dataset": "LongMemEval",
        "split": "development",
        "status": "frozen",
        "seed": 20260822,
        "ids": selected_long,
        "strata": {
            task_id: long_eval[task_id]["question_type"] for task_id in selected_long
        },
        "source_manifest": str(long_dev_path.relative_to(ROOT)),
        "source_manifest_sha256": _sha256(long_dev_path),
        "freeze_boundary": common_boundary,
    }
    locomo_manifest = {
        "dataset": "LoCoMo",
        "split": "development",
        "status": "frozen",
        "seed": 20260822,
        "ids": list(LOCOMO_IDS),
        "conversations": list(locomo_dev["ids"]),
        "categories": {
            task_id: locomo_eval[task_id]["category"] for task_id in LOCOMO_IDS
        },
        "source_manifest": str(locomo_dev_path.relative_to(ROOT)),
        "source_manifest_sha256": _sha256(locomo_dev_path),
        "freeze_boundary": common_boundary,
    }
    _freeze(manifest_root / "p3_stage1_longmemeval.json", long_manifest)
    _freeze(manifest_root / "p3_stage1_locomo.json", locomo_manifest)
    return long_manifest, locomo_manifest


if __name__ == "__main__":
    build()
