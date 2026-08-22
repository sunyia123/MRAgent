from __future__ import annotations

import re
from collections.abc import Sequence

from experience_control.core.models import MemoryBundle, ReaderResult, TaskBrief
from experience_control.core.protocols import MarkdownChatModel
from experience_control.rendering.reader_prompt import render_reader_prompt


_FIELD = re.compile(r"^(答案|使用的记忆|依据)\s*[：:]\s*(.*)$", re.MULTILINE)


class FixedReader:
    def __init__(self, model: MarkdownChatModel, *, temperature: float = 0.1):
        self.model = model
        self.temperature = temperature

    @staticmethod
    def _parse(response: str, allowed_ids: set[str]) -> ReaderResult:
        fields = {name: value.strip() for name, value in _FIELD.findall(response)}
        if "答案" not in fields:
            raise ValueError("reader response is missing the 答案 field")
        raw_ids = re.split(r"[,，、\s]+", fields.get("使用的记忆", ""))
        cited = tuple(
            memory_id
            for memory_id in raw_ids
            if memory_id and memory_id != "无" and memory_id in allowed_ids
        )
        return ReaderResult(
            answer=fields["答案"],
            cited_memory_ids=cited,
            rationale=fields.get("依据", ""),
            raw_response=response,
        )

    def answer(
        self, task: TaskBrief, bundles: Sequence[MemoryBundle]
    ) -> ReaderResult:
        prompt = render_reader_prompt(task, bundles)
        response = self.model.chat_markdown(
            [
                {
                    "role": "system",
                    "content": (
                        "你是固定 Reader。只能使用给出的历史记忆回答；"
                        "不得推测未提供的信息，并严格使用要求的 Markdown 字段。"
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            temperature=self.temperature,
        )
        return self._parse(response, {bundle.memory_id for bundle in bundles})
