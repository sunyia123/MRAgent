from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def estimate_workload(
    longmemeval_online_path: Path, locomo_online_path: Path
) -> dict[str, Any]:
    longmemeval = json.loads(longmemeval_online_path.read_text(encoding="utf-8"))
    locomo = json.loads(locomo_online_path.read_text(encoding="utf-8"))
    conversations = {}
    for task in locomo:
        conversations.setdefault(task["conversation_id"], task["sessions"])
    lm_sessions = sum(len(task["sessions"]) for task in longmemeval)
    locomo_sessions = sum(len(sessions) for sessions in conversations.values())
    return {
        "longmemeval": {
            "task_count": len(longmemeval),
            "session_count": lm_sessions,
            "visible_turn_count": sum(
                len(session["turns"])
                for task in longmemeval
                for session in task["sessions"]
            ),
        },
        "locomo": {
            "conversation_count": len(conversations),
            "question_count": len(locomo),
            "session_count": locomo_sessions,
            "visible_turn_count": sum(
                len(session["turns"])
                for sessions in conversations.values()
                for session in sessions
            ),
        },
        "preprocessing_model_call_lower_bound": 2
        * (lm_sessions + locomo_sessions),
        "lower_bound_scope": (
            "One rewrite and one keyword call per session only; excludes embeddings, "
            "candidate query extraction, D0-D6, E0-E6, Reader, Reviewer and Judge."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Estimate frozen P3 dev workload without model calls."
    )
    parser.add_argument(
        "--longmemeval-online",
        type=Path,
        default=Path("runs/p3/input/longmemeval_dev60_online.json"),
    )
    parser.add_argument(
        "--locomo-online",
        type=Path,
        default=Path("runs/p3/input/locomo_dev2_online.json"),
    )
    parser.add_argument(
        "--output", type=Path, default=Path("runs/p3/workload_preflight.json")
    )
    args = parser.parse_args()
    payload = estimate_workload(args.longmemeval_online, args.locomo_online)
    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.output.exists() and args.output.read_text(encoding="utf-8") != serialized:
        raise FileExistsError(f"refusing to overwrite workload preflight: {args.output}")
    args.output.write_text(serialized, encoding="utf-8", newline="\n")
    print(serialized, end="")


if __name__ == "__main__":
    main()
