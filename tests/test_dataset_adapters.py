import json
from dataclasses import asdict

from adapters.datasets.locomo import LoCoMoAdapter
from adapters.datasets.longmemeval import LongMemEvalAdapter
from data.get_data import get_data
from experience_control.core.models import OnlineTask


def test_online_tasks_exclude_eval_only_labels_and_support_both_turn_policies(tmp_path):
    record = {
        "question_id": "q1",
        "question_type": "single-session-assistant",
        "question": "What did the assistant suggest?",
        "question_date": "2023/04/01",
        "answer": "A walk",
        "answer_session_ids": ["s1"],
        "haystack_dates": ["2023/03/01"],
        "haystack_session_ids": ["s1"],
        "haystack_sessions": [[
            {"role": "user", "content": "Any idea?"},
            {"role": "assistant", "content": "Take a walk", "has_answer": True},
        ]],
    }
    path = tmp_path / "lm.json"
    path.write_text(json.dumps([record]), encoding="utf-8")

    full = LongMemEvalAdapter(path, turn_policy="full").online_tasks()[0]
    upstream = LongMemEvalAdapter(
        path, turn_policy="upstream_user_only"
    ).online_tasks()[0]
    serialized = json.dumps(asdict(full), ensure_ascii=False)

    assert isinstance(full, OnlineTask)
    assert len(full.sessions[0]["turns"]) == 2
    assert len(upstream.sessions[0]["turns"]) == 1
    assert "A walk" not in serialized
    assert "single-session-assistant" not in serialized
    assert "has_answer" not in serialized
    assert LongMemEvalAdapter(path).eval_labels()["q1"]["answer"] == "A walk"

    mragent_path = tmp_path / "mragent_lm.json"
    mragent_path.write_text(
        json.dumps(LongMemEvalAdapter(path, turn_policy="full").mragent_records()),
        encoding="utf-8",
    )
    _, _, _, full_raw = get_data("LM", str(mragent_path), turn_policy="full")
    _, _, _, upstream_raw = get_data(
        "LM", str(mragent_path), turn_policy="upstream_user_only"
    )
    assert full_raw["q1"]["D1"]["D1:2"] == "assistant:Take a walk"
    assert "D1:2" not in upstream_raw["q1"]["D1"]


def test_locomo_online_task_has_same_common_type_without_eval_labels(tmp_path):
    record = {
        "sample_id": "conv-1",
        "conversation": {
            "speaker_a": "Alice",
            "speaker_b": "Bob",
            "session_1": [
                {"speaker": "Alice", "dia_id": "D1:1", "text": "Hello"}
            ],
            "session_1_date_time": "2023-01-01",
        },
        "qa": [
            {"question": "Who spoke?", "answer": "Alice", "category": 4, "evidence": ["D1:1"]}
        ],
    }
    path = tmp_path / "locomo.json"
    path.write_text(json.dumps([record]), encoding="utf-8")

    task = LoCoMoAdapter(path).online_tasks()[0]
    serialized = json.dumps(asdict(task), ensure_ascii=False)

    assert isinstance(task, OnlineTask)
    assert "Alice" in serialized
    assert '"category"' not in serialized
    assert '"evidence"' not in serialized
    assert LoCoMoAdapter(path).eval_labels()[task.task_id]["answer"] == "Alice"


def test_locomo_adversarial_eval_label_does_not_require_missing_answer(tmp_path):
    path = tmp_path / "locomo.json"
    path.write_text(
        json.dumps(
            [
                {
                    "sample_id": "conv-26",
                    "conversation": {
                        "session_1": [
                            {"speaker": "A", "dia_id": "D1:1", "text": "Fact"}
                        ]
                    },
                    "qa": [
                        {
                            "question": "Unsupported claim?",
                            "adversarial_answer": "Yes",
                            "evidence": [],
                            "category": 5,
                        }
                    ],
                }
            ]
        ),
        encoding="utf-8",
    )

    labels = LoCoMoAdapter(path).eval_labels()

    assert labels["conv-26:q1"]["answer"] == "Not mentioned in the conversation"
