from __future__ import annotations

import json
import math
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RUN_ROOT = ROOT / "runs" / "p0"
INPUT_ROOT = RUN_ROOT / "input"


def _stage(name: str, kind: str, path: Path, total: int) -> dict:
    return {
        "name": name,
        "kind": kind,
        "path": str(path.resolve()),
        "total": total,
        "weight": total,
    }


def main() -> None:
    selection = json.loads((INPUT_ROOT / "manifest.json").read_text(encoding="utf-8"))
    lm_samples = selection["samples"]["longmemeval"]
    locomo_records = json.loads(
        (INPUT_ROOT / "dataset_locomo.json").read_text(encoding="utf-8")
    )
    stages = []
    lm_tags = {
        "single-session-user": "p0_user",
        "single-session-assistant": "p0_assistant",
    }
    for sample in lm_samples:
        sample_id = sample["sample_id"]
        total = math.ceil(sample["sessions"] / 1)
        stages.extend(
            [
                _stage(
                    f"LM {sample_id} rewrite",
                    "jsonl_lines",
                    ROOT / "data" / "LM" / "rewrite_deepseekv4flash" / f"{sample_id}_rewrite.json",
                    total,
                ),
                _stage(
                    f"LM {sample_id} keywords",
                    "jsonl_lines",
                    ROOT / "data" / "LM" / "keyword_deepseekv4flash" / f"{sample_id}_keyword.json",
                    total,
                ),
                _stage(
                    f"LM {sample_id} embedding",
                    "file_exists",
                    ROOT / "data" / "LM" / "embedding" / "gpt_deepseekv4flash" / f"{sample_id}_embedding.pkl",
                    1,
                ),
                _stage(
                    f"LM {sample_id} answer",
                    "jsonl_lines",
                    ROOT
                    / "result"
                    / "LM"
                    / f"{sample_id}_result_deepseekv4flash_{lm_tags[sample['question_type']]}.jsonl",
                    1,
                ),
            ]
        )
    for record in locomo_records:
        sample_id = record["sample_id"]
        session_total = sum(
            1 for key in record["conversation"] if key.startswith("session_") and key.removeprefix("session_").isdigit()
        )
        stages.extend(
            [
                _stage(
                    f"LoCoMo {sample_id} rewrite",
                    "jsonl_lines",
                    ROOT / "data" / "locomo" / "rewrite_deepseekv4flash" / f"{sample_id}_rewrite.json",
                    session_total,
                ),
                _stage(
                    f"LoCoMo {sample_id} keywords",
                    "jsonl_lines",
                    ROOT / "data" / "locomo" / "keyword_deepseekv4flash" / f"{sample_id}_keyword.json",
                    session_total,
                ),
                _stage(
                    f"LoCoMo {sample_id} embedding",
                    "file_exists",
                    ROOT / "data" / "locomo" / "embedding" / "gpt_deepseekv4flash" / f"{sample_id}_embedding.pkl",
                    1,
                ),
                _stage(
                    f"LoCoMo {sample_id} answer",
                    "jsonl_lines",
                    ROOT / "result" / "locomo" / f"{sample_id}_result_deepseekv4flash_p0.jsonl",
                    1,
                ),
            ]
        )
    stages.append(
        _stage("P0 validation", "file_exists", RUN_ROOT / "complete.json", 1)
    )
    manifest = {
        "task_title": "MRAgent P0 bounded upstream baseline",
        "process_ids": [],
        "poll_seconds": 5,
        "stall_warning_minutes": 15,
        "status_path": str((RUN_ROOT / "progress_status.json").resolve()),
        "stages": stages,
    }
    (RUN_ROOT / "progress_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
