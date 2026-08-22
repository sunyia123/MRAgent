from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapters.datasets.locomo import LoCoMoAdapter
from adapters.datasets.longmemeval import LongMemEvalAdapter


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare the bounded P0 upstream smoke set.")
    parser.add_argument(
        "--longmemeval",
        type=Path,
        default=ROOT / "data" / "official" / "longmemeval_s_cleaned.json",
    )
    parser.add_argument(
        "--locomo",
        type=Path,
        default=ROOT / "data" / "official" / "locomo10.json",
    )
    parser.add_argument("--output", type=Path, default=ROOT / "runs" / "p0" / "input")
    args = parser.parse_args()

    lm_source = json.loads(args.longmemeval.read_text(encoding="utf-8"))
    selected_lm = []
    for question_type in ("single-session-user", "single-session-assistant"):
        selected_lm.append(next(row for row in lm_source if row["question_type"] == question_type))
    lm_ids = {row["question_id"] for row in selected_lm}

    locomo_source = json.loads(args.locomo.read_text(encoding="utf-8"))
    selected_locomo_ids = {row["sample_id"] for row in locomo_source[:2]}

    lm_records = LongMemEvalAdapter(
        args.longmemeval, turn_policy="upstream_user_only"
    ).mragent_records(lm_ids)
    locomo_records = LoCoMoAdapter(args.locomo).mragent_records(selected_locomo_ids)
    for record in locomo_records:
        record["qa"] = record["qa"][:1]

    args.output.mkdir(parents=True, exist_ok=True)
    lm_output = args.output / "dataset_LM.json"
    locomo_output = args.output / "dataset_locomo.json"
    lm_output.write_text(json.dumps(lm_records, ensure_ascii=False), encoding="utf-8")
    locomo_output.write_text(json.dumps(locomo_records, ensure_ascii=False), encoding="utf-8")
    lm_adapter = LongMemEvalAdapter(
        args.longmemeval, turn_policy="upstream_user_only"
    )
    online_lm = [asdict(task) for task in lm_adapter.online_tasks(lm_ids)]
    eval_lm = lm_adapter.eval_labels(lm_ids)
    online_locomo = [
        asdict(task) for task in LoCoMoAdapter(locomo_output).online_tasks()
    ]
    eval_locomo = LoCoMoAdapter(locomo_output).eval_labels()
    for name, value in (
        ("online_LM.json", online_lm),
        ("eval_LM.json", eval_lm),
        ("online_locomo.json", online_locomo),
        ("eval_locomo.json", eval_locomo),
    ):
        (args.output / name).write_text(
            json.dumps(value, ensure_ascii=False), encoding="utf-8"
        )

    manifest = {
        "purpose": "P0 bounded upstream execution; not a benchmark result",
        "selection": {
            "longmemeval": "first source-order single-session-user and single-session-assistant records",
            "locomo": "first two source-order conversations, first QA only",
        },
        "turn_policy": {"longmemeval": "upstream_user_only", "locomo": "full"},
        "sources": {
            "longmemeval": {
                "path": str(args.longmemeval.resolve()),
                "sha256": _sha256(args.longmemeval),
            },
            "locomo": {
                "path": str(args.locomo.resolve()),
                "sha256": _sha256(args.locomo),
            },
        },
        "samples": {
            "longmemeval": [
                {
                    "sample_id": row["question_id"],
                    "question_type": row["question_type"],
                    "sessions": len(row["haystack_sessions"]),
                }
                for row in selected_lm
            ],
            "locomo": [
                {"sample_id": row["sample_id"], "questions_run": 1}
                for row in locomo_records
            ],
        },
    }
    (args.output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
