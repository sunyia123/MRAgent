from __future__ import annotations

from collections.abc import Sequence

from experience_control.core.models import MemoryBundle, TaskBrief
from experience_control.core.protocols import MarkdownChatModel
from experience_control.rendering.memory_card import render_memory_card
from experience_control.rendering.task_brief import render_task_brief
from experience_control.selection.common import (
    SelectionDecision,
    call_markdown_with_parse_retries,
)
from experience_control.selection.parser import parse_selection_decision


def _render_selected(bundles: Sequence[MemoryBundle]) -> str:
    if not bundles:
        return "当前尚未选择经验。"
    return "\n\n".join(render_memory_card(bundle) for bundle in bundles)


class SetConditionedSelector:
    """Judge a candidate relative to the set already selected for this task."""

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

    def decide(
        self,
        task: TaskBrief,
        selected_bundles: Sequence[MemoryBundle],
        candidate: MemoryBundle,
        *,
        max_attempts: int | None = None,
    ) -> SelectionDecision:
        selected_ids = {bundle.memory_id for bundle in selected_bundles}
        if candidate.memory_id in selected_ids:
            raise ValueError("candidate is already in the selected experience set")
        prompt = f"""# 任务简报

{render_task_brief(task)}

# 当前已经选择的经验

{_render_selected(selected_bundles)}

# 新候选经验

{render_memory_card(candidate)}

# 判断要求

结合当前已选经验，判断新候选能否带来新增、互补或修正信息。
不得回答当前问题，也不得推测标准答案。处理动作只能选择“纳入”“待组合”“替换”或“排除”。
只有新候选明确优于某条已选经验时才能替换，并准确填写被替换的经验 ID。

# 输出格式

处理：纳入、待组合、替换或排除
替换目标：仅替换时填写已选经验 ID；否则填写“无”
是否继续检查候选：是或否

理由：一句具体理由
补全或修正的信息：新增或修正了什么；没有则写“无”
仍缺信息：还缺什么；没有则写“无”
"""
        parsed = call_markdown_with_parse_retries(
            self.model,
            system_prompt=(
                "你是基于当前经验集工作的经验 Selector。"
                "绝不直接回答问题，严格输出中文自然语言 Markdown。"
            ),
            user_prompt=prompt,
            parser=lambda raw: parse_selection_decision(
                raw,
                candidate_id=candidate.memory_id,
                allow_replace=True,
                current_memory_ids=selected_ids,
            ),
            temperature=self.temperature,
            max_retries=self.max_parse_retries,
            max_attempts=max_attempts,
        )
        decision = parsed.value
        return SelectionDecision(
            candidate_id=decision.candidate_id,
            action=decision.action,
            continue_checking=decision.continue_checking,
            reason=decision.reason,
            information_gain=decision.information_gain,
            missing_information=decision.missing_information,
            replacement_target_id=decision.replacement_target_id,
            raw_markdown=decision.raw_markdown,
            raw_attempts=parsed.raw_attempts,
        )

