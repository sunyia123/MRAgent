from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experience_control.core.models import OnlineTask
from experience_control.evaluation import JudgeRunner, UsageRecorder
from experiments.longmemeval_formal_common import (
    FORMAL_CONDITIONS,
    append_jsonl,
    formal_run_metadata,
    load_scope,
    to_online_task,
)
from experiments.run_longmemeval_control import LongMemEvalControlRunner
from llm.controller import LLM


class _SeparatedFileAdapter:
    def __init__(self, online_path: Path, evaluation_path: Path):
        self.online_path = online_path
        self.evaluation_path = evaluation_path

    def online_tasks(self, ids: set[str]) -> list[OnlineTask]:
        values = json.loads(self.online_path.read_text(encoding="utf-8"))
        tasks = [to_online_task(value) for value in values]
        if {task.task_id for task in tasks} != ids:
            raise ValueError("formal online input does not match requested IDs")
        return tasks

    def eval_labels(self, ids: set[str]) -> dict[str, dict]:
        values = json.loads(self.evaluation_path.read_text(encoding="utf-8"))
        if set(values) != ids:
            raise ValueError("formal evaluation input does not match requested IDs")
        return values


def _write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def run(split: str) -> None:
    manifest, commit, output_root = load_scope(split)
    input_root = output_root / "inputs"
    control_root = output_root / "controls"
    raw_path = control_root / "raw.jsonl"
    usage_path = control_root / "usage.jsonl"
    progress_path = control_root / "progress.jsonl"
    metadata = formal_run_metadata(commit, manifest, split)
    manifest_name = (
        "longmemeval_dev_60.json"
        if split == "development"
        else "longmemeval_test_440.json"
    )

    adapter = _SeparatedFileAdapter(
        input_root / "online.json", input_root / "evaluation.json"
    )
    judge = JudgeRunner(
        LLM(),
        control_root / "judge_cache.jsonl",
        usage_recorder=UsageRecorder(usage_path),
        temperature=0.1,
        max_parse_retries=2,
        judge_id="longmemeval-fixed-markdown-judge-v1",
    )
    runner = LongMemEvalControlRunner(
        manifest_path=ROOT / "manifests" / manifest_name,
        adapter=adapter,
        candidate_pool_dir=output_root / "shared_candidates" / "pools",
        raw_log_path=raw_path,
        usage_log_path=usage_path,
        model_factory=lambda role, task_id: LLM(),
        frozen_fullturn_path=(
            output_root / "shared_candidates" / "frozen_fullturn.json"
        ),
        judge_runner=judge,
        condition_names=FORMAL_CONDITIONS,
        run_metadata=metadata,
        expected_split=split,
    )
    try:
        result = runner.run()
        online_counts = {
            condition: sum(
                row["condition_id"] == condition for row in result["online_results"]
            )
            for condition in FORMAL_CONDITIONS.values()
        }
        offline_counts = {
            condition: sum(
                row["condition_id"] == condition for row in result["offline_results"]
            )
            for condition in FORMAL_CONDITIONS.values()
        }
        expected = len(manifest["ids"])
        if any(value != expected for value in (*online_counts.values(), *offline_counts.values())):
            raise RuntimeError("formal condition counts are incomplete")
        _write_json(
            control_root / "complete.json",
            {
                "status": "complete",
                **metadata,
                "online_counts": online_counts,
                "offline_counts": offline_counts,
                "raw_trace": str(raw_path.resolve()),
                "usage_trace": str(usage_path.resolve()),
            },
        )
    except Exception as error:
        append_jsonl(
            progress_path,
            {
                "event": "failure",
                "error_type": type(error).__name__,
                "error": str(error),
                **metadata,
            },
        )
        raise


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("development", "main_test"), required=True)
    args, _ = parser.parse_known_args()
    run(args.split)


if __name__ == "__main__":
    main()
