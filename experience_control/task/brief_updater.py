from __future__ import annotations

from collections.abc import Sequence

from experience_control.core.models import MemoryBundle, TaskBrief
from experience_control.core.protocols import MarkdownChatModel
from experience_control.rendering.task_brief import render_task_brief
from experience_control.selection.common import call_markdown_with_parse_retries
from experience_control.task.brief_builder import (
    TaskBriefResult,
    parse_task_brief_markdown,
)


def _selected_summaries(bundles: Sequence[MemoryBundle]) -> str:
    if not bundles:
        return "尚未选择经验。"
    return "\n".join(
        f"- {bundle.memory_id}｜{bundle.title}：{bundle.summary}" for bundle in bundles
    )


class TaskBriefUpdater:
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

    def update(
        self,
        task: TaskBrief,
        selected_bundles: Sequence[MemoryBundle],
        *,
        max_attempts: int | None = None,
    ) -> TaskBriefResult:
        prompt = f"""# 当前问题

{task.raw_question}

# 更新前任务简报

{render_task_brief(task)}

# 当前已经选择的经验摘要

{_selected_summaries(selected_bundles)}

请只根据当前问题和上述已选经验摘要更新任务状态，不要回答问题，也不要引入外部事实。

# 输出格式

目标：一句话描述需要完成的判断

已经确认：
- 已由当前问题或已选经验覆盖的信息；没有则写“无”

仍需查清：
- 尚缺的信息；没有则写“无”

需要排除：
- 混淆项；没有则写“无”
"""
        parsed = call_markdown_with_parse_retries(
            self.model,
            system_prompt=(
                "你是任务简报状态更新器，只更新覆盖情况与剩余信息需求。"
                "不得回答问题，严格输出中文自然语言 Markdown。"
            ),
            user_prompt=prompt,
            parser=lambda raw: parse_task_brief_markdown(
                raw,
                task_id=task.task_id,
                raw_question=task.raw_question,
                temporal_anchor=task.temporal_anchor,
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

