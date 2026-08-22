from __future__ import annotations

import json
import re
from pathlib import Path

from experience_control.core.models import OnlineTask


class LoCoMoAdapter:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    def _records(self) -> list[dict]:
        return json.loads(self.path.read_text(encoding="utf-8"))

    @staticmethod
    def _sessions(record: dict) -> tuple[dict, ...]:
        conversation = record["conversation"]
        keys = sorted(
            (key for key in conversation if re.fullmatch(r"session_\d+", key)),
            key=lambda key: int(key.split("_")[1]),
        )
        sessions = []
        for key in keys:
            turns = []
            for turn in conversation[key]:
                text = turn["text"]
                if turn.get("blip_caption"):
                    text = f"{text} and shared {turn['blip_caption']}"
                turns.append(
                    {
                        "turn_id": turn["dia_id"],
                        "role": turn["speaker"],
                        "content": text,
                    }
                )
            sessions.append(
                {
                    "session_id": key,
                    "session_index": int(key.split("_")[1]),
                    "date": conversation.get(f"{key}_date_time"),
                    "turns": turns,
                }
            )
        return tuple(sessions)

    def online_tasks(self) -> list[OnlineTask]:
        tasks = []
        for record in self._records():
            sessions = self._sessions(record)
            for question_index, qa in enumerate(record["qa"], start=1):
                tasks.append(
                    OnlineTask(
                        task_id=f"{record['sample_id']}:q{question_index}",
                        conversation_id=record["sample_id"],
                        question=qa["question"],
                        temporal_anchor=None,
                        sessions=sessions,
                    )
                )
        return tasks

    def eval_labels(self) -> dict[str, dict]:
        labels = {}
        for record in self._records():
            for question_index, qa in enumerate(record["qa"], start=1):
                answer = (
                    "Not mentioned in the conversation"
                    if qa.get("category") == 5
                    else qa["answer"]
                )
                labels[f"{record['sample_id']}:q{question_index}"] = {
                    "answer": answer,
                    "evidence": qa.get("evidence", []),
                    "category": qa["category"],
                }
        return labels

    def mragent_records(self, sample_ids: set[str] | None = None) -> list[dict]:
        records = self._records()
        if sample_ids is None:
            return records
        return [record for record in records if record["sample_id"] in sample_ids]
