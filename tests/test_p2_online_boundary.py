import subprocess
import sys
from pathlib import Path

import pytest

from scripts.run_p2_acceptance import _assert_online_only


def test_online_boundary_accepts_task_without_evaluation_fields():
    _assert_online_only(
        {
            "task_id": "q1",
            "question": "What happened?",
            "sessions": [
                {
                    "turns": [
                        {"turn_id": "D1:1", "role": "user", "content": "I left."}
                    ]
                }
            ],
        }
    )


def test_p2_script_entrypoint_resolves_repo_imports():
    root = Path(__file__).resolve().parents[1]
    completed = subprocess.run(
        [sys.executable, "scripts/run_p2_acceptance.py", "--help"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr


@pytest.mark.parametrize(
    "field",
    [
        "answer",
        "answer_session_ids",
        "category",
        "evidence",
        "gold_answer",
        "has_answer",
        "judge_result",
        "llm_score",
        "official_evidence",
        "question_type",
    ],
)
def test_online_boundary_rejects_evaluation_fields_at_any_depth(field):
    with pytest.raises(ValueError, match="forbidden online fields"):
        _assert_online_only({"sessions": [{field: "hidden"}]})
