from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.longmemeval_formal_common import git_commit


def _write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def _command(module: str, split: str, *, model_calls: bool) -> list[str]:
    command = [
        str(ROOT / ".venv" / "Scripts" / "python.exe"),
        "-m",
        module,
        "--split",
        split,
    ]
    if model_calls:
        command.extend(["--model", "deepseekv4flash"])
    return command


def _run(command: list[str], environment: dict[str, str], log_path: Path) -> None:
    with log_path.open("a", encoding="utf-8", newline="\n") as log:
        log.write(f"COMMAND: {json.dumps(command, ensure_ascii=False)}\n")
        log.flush()
        completed = subprocess.run(
            command,
            cwd=ROOT,
            env=environment,
            stdout=log,
            stderr=subprocess.STDOUT,
            check=False,
        )
        log.write(f"EXIT_CODE: {completed.returncode}\n")
        log.flush()
    if completed.returncode != 0:
        raise RuntimeError(
            f"formal command failed with exit code {completed.returncode}: {command}"
        )


def main() -> None:
    key = os.getenv("SILICONFLOW_API_KEY", "").strip()
    if not key:
        raise RuntimeError("SILICONFLOW_API_KEY is not set")
    commit = git_commit(require_clean=True)
    commit_root = ROOT / "runs" / "formal" / "longmemeval" / commit
    progress_path = commit_root / "progress_manifest.json"
    log_path = commit_root / "formal_runner.log"
    master_complete = commit_root / "complete.json"
    started_at = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    _write_json(
        progress_path,
        {
            "task_title": "LongMemEval L0-L6 formal dev60 then unseen test440",
            "process_ids": [os.getpid()],
            "started_at": started_at,
            "poll_seconds": 5,
            "stall_warning_minutes": 30,
            "status_path": str(commit_root / "progress_status.json"),
            "git_commit": commit,
            "model": "deepseek-ai/DeepSeek-V4-Flash",
            "temperature": 0.1,
            "stages": [
                {"name": "dev60 inputs", "kind": "file_exists", "path": "dev60/inputs/metadata.json", "total": 1, "weight": 1},
                {"name": "dev60 shared preprocess", "kind": "jsonl_lines", "path": "dev60/shared_preprocess/completed_steps.jsonl", "total": 180, "weight": 180},
                {"name": "dev60 candidates", "kind": "jsonl_lines", "path": "dev60/shared_candidates/pool_index.jsonl", "total": 60, "weight": 60},
                {"name": "dev60 L0-L6", "kind": "jsonl_lines", "path": "dev60/controls/raw.jsonl", "total": 840, "weight": 840},
                {"name": "configuration freeze", "kind": "file_exists", "path": "frozen_configuration.json", "total": 1, "weight": 1},
                {"name": "test440 inputs", "kind": "file_exists", "path": "test440/inputs/metadata.json", "total": 1, "weight": 1},
                {"name": "test440 shared preprocess", "kind": "jsonl_lines", "path": "test440/shared_preprocess/completed_steps.jsonl", "total": 1320, "weight": 1320},
                {"name": "test440 candidates", "kind": "jsonl_lines", "path": "test440/shared_candidates/pool_index.jsonl", "total": 440, "weight": 440},
                {"name": "test440 L0-L6", "kind": "jsonl_lines", "path": "test440/controls/raw.jsonl", "total": 6160, "weight": 6160},
                {"name": "selection report", "kind": "file_exists", "path": "reports/LongMemEval_experience_selection_report.md", "total": 1, "weight": 1},
                {"name": "formal LongMemEval complete", "kind": "file_exists", "path": "complete.json", "total": 1, "weight": 1},
            ],
        },
    )

    environment = os.environ.copy()
    environment.update(
        {
            "OPENAI_COMPATIBLE_API_KEY": key,
            "OPENAI_COMPATIBLE_BASE_URL": "https://api.siliconflow.cn/v1",
            "EMBEDDING_API_KEY": key,
            "EMBEDDING_BASE_URL": "https://api.siliconflow.cn/v1",
            "EMBEDDING_MODEL": "BAAI/bge-m3",
            "MODEL_TEMPERATURE": "0.1",
            "REWRITE_RETRY_TEMPERATURE": "0.1",
            "KEYWORD_RETRY_TEMPERATURE": "0.1",
            "LLM_TIMEOUT_SECONDS": "180",
            "LLM_SDK_MAX_RETRIES": "1",
            "LLM_CALL_MAX_ATTEMPTS": "3",
            "LLM_STREAM_TEXT": "false",
            "LLM_MAX_TOKENS": "16384",
            "LLM_DISABLE_THINKING": "true",
            "PYTHONUTF8": "1",
        }
    )
    try:
        for split in ("development", "main_test"):
            _run(
                _command(
                    "experiments.longmemeval_formal_inputs",
                    split,
                    model_calls=False,
                ),
                environment,
                log_path,
            )
            for module in (
                "experiments.longmemeval_formal_preprocess",
                "experiments.longmemeval_formal_candidates",
                "experiments.longmemeval_formal_control",
            ):
                _run(
                    _command(module, split, model_calls=True),
                    environment,
                    log_path,
                )
            if split == "development":
                _run(
                    [
                        str(ROOT / ".venv" / "Scripts" / "python.exe"),
                        "-m",
                        "experiments.freeze_longmemeval_formal_config",
                    ],
                    environment,
                    log_path,
                )
        _run(
            [
                str(ROOT / ".venv" / "Scripts" / "python.exe"),
                "-m",
                "experiments.report_longmemeval_selection",
            ],
            environment,
            log_path,
        )
        _write_json(
            master_complete,
            {
                "status": "complete",
                "git_commit": commit,
                "development": "dev60/controls/complete.json",
                "main_test": "test440/controls/complete.json",
                "frozen_configuration": "frozen_configuration.json",
            },
        )
    except Exception as error:
        _write_json(
            commit_root / "failure.json",
            {
                "status": "failed",
                "git_commit": commit,
                "error_type": type(error).__name__,
                "error": str(error),
            },
        )
        raise


if __name__ == "__main__":
    main()
