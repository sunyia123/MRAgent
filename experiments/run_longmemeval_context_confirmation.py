from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from experience_control.reporting.change_log import record_change
from experiments.run_longmemeval_context_mvp import (
    ContextMvpConfig,
    ContextMvpRunner,
    _ensure_development_inputs,
    _evaluation_loader,
    _real_dependencies,
)
from experiments.scientific_common import (
    ROOT,
    assert_online_only,
    git_commit,
    to_online_task,
)


PROTOCOL_VERSION = "longmemeval-context-confirmation-v2"
MANIFEST_PATH = ROOT / "manifests" / "longmemeval_context_confirmation_48.json"
DEV_MANIFEST_PATH = ROOT / "manifests" / "longmemeval_dev_60.json"
PILOT_MANIFEST_PATH = ROOT / "manifests" / "longmemeval_context_mvp_12.json"
LIVE_REPORT_PATH = ROOT / "reports" / "live" / "LongMemEval_Context_Confirmation_进度.md"
FINAL_REPORT_PATH = ROOT / "reports" / "LongMemEval_任务环境集合选择_开发确认.md"
CHAT_CALL_LIMIT = 430


def output_root_for(commit: str) -> Path:
    return ROOT / "runs" / "scientific" / "context_confirmation" / commit / "dev48"


def load_confirmation_manifest() -> dict[str, Any]:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    development = json.loads(DEV_MANIFEST_PATH.read_text(encoding="utf-8"))
    pilot = json.loads(PILOT_MANIFEST_PATH.read_text(encoding="utf-8"))
    expected = [task_id for task_id in development["ids"] if task_id not in pilot["ids"]]
    boundary = manifest.get("freeze_boundary", {})
    if (
        manifest.get("dataset") != "LongMemEval"
        or manifest.get("split") != "development_context_confirmation"
        or manifest.get("status") != "frozen"
        or manifest.get("count") != 48
        or manifest.get("ids") != expected
        or boundary.get("unseen_during_context_v2_and_selector_v2_changes") is not True
        or boundary.get("prompt_development_ids_excluded") is not True
    ):
        raise ValueError("invalid frozen LongMemEval Context confirmation manifest")
    return manifest


def run_cli(*, task_ids: Sequence[str] | None = None) -> int:
    manifest = load_confirmation_manifest()
    development = json.loads(DEV_MANIFEST_PATH.read_text(encoding="utf-8"))
    commit = git_commit(require_clean=True)
    input_root = _ensure_development_inputs(development)
    online_values = json.loads((input_root / "online.json").read_text(encoding="utf-8"))
    assert_online_only(online_values)
    by_id: Mapping[str, Mapping[str, Any]] = {
        str(value["task_id"]): value for value in online_values
    }
    ordered = tuple(to_online_task(by_id[task_id]) for task_id in manifest["ids"])
    model_factory, embedder, tokenizer = _real_dependencies()
    runner = ContextMvpRunner(
        manifest=manifest,
        commit=commit,
        output_root=output_root_for(commit),
        online_tasks=ordered,
        evaluation_loader=_evaluation_loader(input_root / "evaluation.json"),
        embedder=embedder,
        tokenizer=tokenizer,
        model_factory=model_factory,
        config=ContextMvpConfig(chat_call_limit=CHAT_CALL_LIMIT),
        protocol_version=PROTOCOL_VERSION,
        manifest_path=MANIFEST_PATH,
        stage_label="LongMemEval Context confirmation dev48",
        live_report_path=LIVE_REPORT_PATH,
        final_report_path=FINAL_REPORT_PATH,
        report_title="LongMemEval 任务—环境集合选择开发确认",
        snapshot_prefix="context-confirmation",
        snapshot_counts=(12, 24, 36, 48),
    )
    record_change(
        ROOT / "reports" / "live" / "change_log.md",
        event_type="context_confirmation_formal_run",
        commit=commit,
        config_hash=runner.config_hash,
        detail="Started the frozen 48-task confirmation set; the 12 Prompt-development tasks are excluded.",
    )
    return runner.run(task_ids=task_ids)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--task-id",
        action="append",
        dest="task_ids",
        help="Run or repair one frozen confirmation task; repeat for multiple tasks.",
    )
    args = parser.parse_args()
    run_cli(task_ids=args.task_ids)


if __name__ == "__main__":
    main()
