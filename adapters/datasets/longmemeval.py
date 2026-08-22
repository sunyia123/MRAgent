from __future__ import annotations

import json
from pathlib import Path

from experience_control.core.models import OnlineTask


class LongMemEvalAdapter:
    TURN_POLICIES = {"upstream_user_only", "full"}

    def __init__(self, path: str | Path, *, turn_policy: str = "full"):
        if turn_policy not in self.TURN_POLICIES:
            raise ValueError(f"unsupported turn policy: {turn_policy}")
        self.path = Path(path)
        self.turn_policy = turn_policy

    def _records(self) -> list[dict]:
        return json.loads(self.path.read_text(encoding="utf-8"))

    def online_tasks(self, question_ids: set[str] | None = None) -> list[OnlineTask]:
        tasks = []
        for record in self._records():
            if question_ids is not None and record["question_id"] not in question_ids:
                continue
            sessions = []
            for session_index, (session_id, date, turns) in enumerate(
                zip(
                    record["haystack_session_ids"],
                    record["haystack_dates"],
                    record["haystack_sessions"],
                ),
                start=1,
            ):
                visible_turns = []
                for turn_index, turn in enumerate(turns, start=1):
                    role = turn["role"]
                    if self.turn_policy == "upstream_user_only" and role != "user":
                        continue
                    visible_turns.append(
                        {
                            "turn_id": f"D{session_index}:{turn_index}",
                            "role": role,
                            "content": turn["content"],
                        }
                    )
                sessions.append(
                    {
                        "session_id": session_id,
                        "session_index": session_index,
                        "date": date,
                        "turns": visible_turns,
                    }
                )
            tasks.append(
                OnlineTask(
                    task_id=record["question_id"],
                    conversation_id=record["question_id"],
                    question=record["question"],
                    temporal_anchor=record.get("question_date"),
                    sessions=tuple(sessions),
                )
            )
        return tasks

    def eval_labels(self, question_ids: set[str] | None = None) -> dict[str, dict]:
        return {
            record["question_id"]: {
                "answer": record["answer"],
                "answer_session_ids": record.get("answer_session_ids", []),
                "question_type": record["question_type"],
                "turn_evidence": [
                    {
                        "session_id": session_id,
                        "turn_index": turn_index,
                    }
                    for session_id, turns in zip(
                        record["haystack_session_ids"], record["haystack_sessions"]
                    )
                    for turn_index, turn in enumerate(turns, start=1)
                    if turn.get("has_answer")
                ],
            }
            for record in self._records()
            if question_ids is None or record["question_id"] in question_ids
        }

    def mragent_records(self, question_ids: set[str] | None = None) -> list[dict]:
        records = []
        for record in self._records():
            if question_ids is not None and record["question_id"] not in question_ids:
                continue
            conversation = {"speaker_a": "user", "speaker_b": "assistant"}
            for session_index, (date, turns) in enumerate(
                zip(record["haystack_dates"], record["haystack_sessions"]), start=1
            ):
                converted_turns = []
                for turn_index, turn in enumerate(turns, start=1):
                    role = turn["role"]
                    if self.turn_policy == "upstream_user_only" and role != "user":
                        continue
                    converted_turns.append(
                        {
                            "speaker": role,
                            "dia_id": f"D{session_index}:{turn_index}",
                            "text": turn["content"],
                        }
                    )
                conversation[f"session_{session_index}"] = converted_turns
                conversation[f"session_{session_index}_date_time"] = date
            records.append(
                {
                    "sample_id": record["question_id"],
                    "conversation": conversation,
                    "qa": [
                        {
                            "question": record["question"],
                            "answer": record["answer"],
                            "evidence": record.get("answer_session_ids", []),
                            "category": record["question_type"],
                        }
                    ],
                    "metadata": {"question_date": record.get("question_date")},
                }
            )
        return records
