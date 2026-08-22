from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RUN_ROOT = ROOT / "runs" / "p3" / "phase1"


def _write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def main() -> None:
    if not os.getenv("SILICONFLOW_API_KEY"):
        raise RuntimeError("SILICONFLOW_API_KEY is not set")
    manifest_path = RUN_ROOT / "progress_manifest.json"
    _write_json(
        manifest_path,
        {
            "task_title": "P3 第一阶段开发集预处理",
            "process_ids": [os.getpid()],
            "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "poll_seconds": 2,
            "stall_warning_minutes": 15,
            "status_path": "progress_status.json",
            "stages": [
                {
                    "name": "LongMemEval 分层 8 题",
                    "kind": "jsonl_lines",
                    "path": "preprocess/longmemeval/completed_steps.jsonl",
                    "total": 24,
                    "weight": 8,
                },
                {
                    "name": "LoCoMo 固定 10 题（2 个 conversation）",
                    "kind": "jsonl_lines",
                    "path": "preprocess/locomo/completed_steps.jsonl",
                    "total": 6,
                    "weight": 2,
                },
                {
                    "name": "预处理完成",
                    "kind": "file_exists",
                    "path": "preprocess_complete.json",
                    "total": 1,
                    "weight": 1,
                },
            ],
        },
    )
    environment = os.environ.copy()
    environment.update(
        {
            "OPENAI_COMPATIBLE_API_KEY": environment["SILICONFLOW_API_KEY"],
            "OPENAI_COMPATIBLE_BASE_URL": "https://api.siliconflow.cn/v1",
            "EMBEDDING_API_KEY": environment["SILICONFLOW_API_KEY"],
            "EMBEDDING_BASE_URL": "https://api.siliconflow.cn/v1",
            "EMBEDDING_MODEL": "BAAI/bge-m3",
            "MODEL_TEMPERATURE": "0.1",
            "REWRITE_RETRY_TEMPERATURE": "0.1",
            "KEYWORD_RETRY_TEMPERATURE": "0.1",
            "LLM_TIMEOUT_SECONDS": "180",
            "LLM_SDK_MAX_RETRIES": "0",
            "LLM_CALL_MAX_ATTEMPTS": "3",
            "LLM_STREAM_TEXT": "false",
            "LLM_MAX_TOKENS": "16384",
            "LLM_DISABLE_THINKING": "true",
            "PYTHONUTF8": "1",
        }
    )
    common = [
        sys.executable,
        "-m",
        "experiments.run_p3_preprocess",
        "--model",
        "deepseekv4flash",
        "--lm-turn-policy",
        "full",
    ]
    commands = [
        common + ["--data", "LM", "--p3-dataset", "longmemeval"],
        common + ["--data", "locomo", "--p3-dataset", "locomo"],
    ]
    try:
        for command in commands:
            completed = subprocess.run(command, cwd=ROOT, env=environment, check=False)
            if completed.returncode != 0:
                raise RuntimeError(
                    f"P3 preprocessing failed with exit code {completed.returncode}"
                )
        _write_json(
            RUN_ROOT / "preprocess_complete.json",
            {
                "status": "PASS",
                "model": "deepseek-ai/DeepSeek-V4-Flash",
                "temperature": 0.1,
                "embedding_model": "BAAI/bge-m3",
                "main_test_allowed": False,
            },
        )
    except Exception as error:
        _write_json(
            RUN_ROOT / "preprocess_failure.json",
            {"status": "FAIL", "error_type": type(error).__name__, "error": str(error)},
        )
        raise


if __name__ == "__main__":
    main()
