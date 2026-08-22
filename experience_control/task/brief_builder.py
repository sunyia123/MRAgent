from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any, Mapping

from experience_control.core.models import TaskBrief
from experience_control.core.protocols import MarkdownChatModel
from experience_control.selection.common import (
    MarkdownParseError,
    call_markdown_with_parse_retries,
)


_HEADINGS = ("目标", "已经确认", "仍需查清", "需要排除")


@dataclass(frozen=True)
class TaskBriefResult:
    task_brief: TaskBrief
    raw_markdown: str
    raw_attempts: tuple[str, ...]

    @property
    def model_call_count(self) -> int:
        return len(self.raw_attempts)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_brief": self.task_brief.to_dict(),
            "raw_markdown": self.raw_markdown,
            "raw_attempts": list(self.raw_attempts),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "TaskBriefResult":
        return cls(
            task_brief=TaskBrief.from_dict(value["task_brief"]),
            raw_markdown=str(value["raw_markdown"]),
            raw_attempts=tuple(value.get("raw_attempts", ())),
        )


def _section(markdown: str, heading: str) -> str:
    alternatives = "|".join(_HEADINGS)
    match = re.search(
        rf"^(?:#{{1,6}}\s*)?{heading}\s*[：:]?\s*(.*?)"
        rf"(?=^(?:#{{1,6}}\s*)?(?:{alternatives})\s*[：:]?|\Z)",
        markdown,
        flags=re.MULTILINE | re.DOTALL,
    )
    if not match:
        raise MarkdownParseError(f"缺少任务简报字段：{heading}")
    return match.group(1).strip()


def _items(value: str) -> tuple[str, ...]:
    items = []
    for line in value.splitlines():
        item = re.sub(r"^\s*(?:[-*]|\d+[.)、])\s*", "", line).strip()
        if item and item not in {"无", "暂无", "没有"}:
            items.append(item)
    return tuple(items)


def parse_task_brief_markdown(
    markdown: str,
    *,
    task_id: str,
    raw_question: str,
    temporal_anchor: str | None,
) -> TaskBrief:
    markdown = re.sub(
        r"^\s*```(?:markdown)?\s*$", "", markdown, flags=re.MULTILINE | re.IGNORECASE
    )
    if re.search(r"^(?:#{1,6}\s*)?答案\s*[：:]", markdown, re.MULTILINE):
        raise MarkdownParseError("任务简报不得包含答案字段")
    objective = _section(markdown, "目标").strip()
    if not objective or objective in {"无", "暂无"}:
        raise MarkdownParseError("任务目标不能为空")
    return TaskBrief(
        task_id=task_id,
        objective=objective,
        known_information=_items(_section(markdown, "已经确认")),
        unresolved_requirements=_items(_section(markdown, "仍需查清")),
        exclusions=_items(_section(markdown, "需要排除")),
        temporal_anchor=temporal_anchor,
        raw_question=raw_question,
    )


class TaskBriefBuilder:
    def __init__(
        self,
        model: MarkdownChatModel,
        *,
        temperature: float = 0.1,
        max_parse_retries: int = 2,
    ):
        self.model = model
        self.temperature = temperature
        self.max_parse_retries = max_parse_retries

    def build(
        self,
        question: str,
        *,
        temporal_anchor: str | None = None,
        task_id: str | None = None,
        max_attempts: int | None = None,
    ) -> TaskBriefResult:
        if not question.strip():
            raise ValueError("question must not be empty")
        resolved_task_id = task_id or hashlib.sha256(
            question.encode("utf-8")
        ).hexdigest()[:16]
        anchor = temporal_anchor or "未提供"
        prompt = f"""# 当前问题

{question}

# 问题时间

{anchor}

# 当前已经选择的经验

尚未选择经验。

请只整理任务状态，不要回答问题，也不要推测任何标准答案。请说明：
1. 当前任务真正需要确认什么；
2. 已经由问题本身确认了哪些信息；
3. 还缺少哪些信息；
4. 需要排除哪些常见混淆。

# 输出格式

目标：一句话描述需要完成的判断

已经确认：
- 已确认信息；没有则写“无”

仍需查清：
- 待确认信息；没有则写“无”

需要排除：
- 混淆项；没有则写“无”
"""
        parsed = call_markdown_with_parse_retries(
            self.model,
            system_prompt=(
                "你是任务简报生成器，只把当前问题整理成任务状态。"
                "不得回答问题，严格输出中文自然语言 Markdown。"
            ),
            user_prompt=prompt,
            parser=lambda raw: parse_task_brief_markdown(
                raw,
                task_id=resolved_task_id,
                raw_question=question,
                temporal_anchor=temporal_anchor,
            ),
            temperature=self.temperature,
            max_retries=self.max_parse_retries,
            max_attempts=max_attempts,
        )
        return TaskBriefResult(
            task_brief=parsed.value,
            raw_markdown=parsed.raw_attempts[-1],
            raw_attempts=parsed.raw_attempts,
        )
