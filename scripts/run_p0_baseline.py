from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN_ROOT = ROOT / "runs" / "p0"
INPUT_ROOT = RUN_ROOT / "input"
PROGRESS_MANIFEST = RUN_ROOT / "progress_manifest.json"


def _write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def _run(command: list[str], environment: dict[str, str]) -> dict:
    started = time.monotonic()
    completed = subprocess.run(command, cwd=ROOT, env=environment, check=False)
    record = {
        "command": command,
        "exit_code": completed.returncode,
        "elapsed_seconds": round(time.monotonic() - started, 3),
    }
    if completed.returncode != 0:
        raise RuntimeError(f"P0 command failed with exit code {completed.returncode}: {command}")
    return record


def main() -> None:
    if not os.getenv("SILICONFLOW_API_KEY"):
        raise RuntimeError("SILICONFLOW_API_KEY is not set")
    manifest = json.loads(PROGRESS_MANIFEST.read_text(encoding="utf-8"))
    manifest["process_ids"] = [os.getpid()]
    manifest["started_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    _write_json(PROGRESS_MANIFEST, manifest)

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
            "LLM_SDK_MAX_RETRIES": "1",
            "LLM_CALL_MAX_ATTEMPTS": "1",
            "LLM_STREAM_TEXT": "true",
            "LLM_MAX_TOKENS": "16384",
            "LLM_DISABLE_THINKING": "true",
            "PYTHONUTF8": "1",
        }
    )
    python = str(ROOT / ".venv" / "Scripts" / "python.exe")
    common = [python, "run.py", "--model", "deepseekv4flash"]
    commands = [
        common
        + [
            "--data",
            "LM",
            "--data-path",
            str(INPUT_ROOT / "dataset_LM.json"),
            "--file",
            "p0_user",
            "--ca",
            "1",
            "--lm_batch",
            "1",
            "--lm-turn-policy",
            "upstream_user_only",
        ],
        common
        + [
            "--data",
            "LM",
            "--data-path",
            str(INPUT_ROOT / "dataset_LM.json"),
            "--file",
            "p0_assistant",
            "--ca",
            "5",
            "--lm_batch",
            "1",
            "--lm-turn-policy",
            "upstream_user_only",
        ],
        common
        + [
            "--data",
            "locomo",
            "--data-path",
            str(INPUT_ROOT / "dataset_locomo.json"),
            "--file",
            "p0",
        ],
    ]

    records = []
    try:
        for command in commands:
            records.append(_run(command, environment))
        result_files = sorted((ROOT / "result" / "LM").glob("*_p0_*.jsonl"))
        result_files += sorted((ROOT / "result" / "locomo").glob("*_p0.jsonl"))
        rows = {
            str(path.relative_to(ROOT)): [
                json.loads(line)
                for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            for path in result_files
        }
        row_counts = {path: len(values) for path, values in rows.items()}
        if len(row_counts) != 4 or any(count != 1 for count in row_counts.values()):
            raise RuntimeError(f"unexpected P0 result files: {row_counts}")
        error_rows = [
            path
            for path, values in rows.items()
            if any(row.get("prediction") == "ERROR" for row in values)
        ]
        if error_rows:
            raise RuntimeError(f"P0 produced ERROR predictions: {error_rows}")
        _write_json(
            RUN_ROOT / "complete.json",
            {
                "status": "PASS",
                "commands": records,
                "result_rows": row_counts,
                "model": "deepseek-ai/DeepSeek-V4-Flash",
                "temperature": 0.1,
                "embedding_model": "BAAI/bge-m3",
                "upstream_commit": "7441506db984b7c4da32e8dbeb2527f2e351270a",
                "prompt_version": "upstream@7441506",
                "longmemeval_turn_policy": "upstream_user_only",
                "longmemeval_batch": 1,
                "stream_text": True,
                "max_tokens": 16384,
                "disable_thinking": True,
            },
        )
    except Exception as error:
        _write_json(
            RUN_ROOT / "failure.json",
            {"status": "FAIL", "commands": records, "error": str(error)},
        )
        raise


if __name__ == "__main__":
    main()
