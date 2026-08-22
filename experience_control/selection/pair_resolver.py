from __future__ import annotations

from collections.abc import Sequence
from itertools import combinations

from experience_control.core.models import MemoryBundle, TaskBrief
from experience_control.core.protocols import MarkdownChatModel
from experience_control.rendering.memory_card import render_memory_card
from experience_control.rendering.task_brief import render_task_brief
from experience_control.selection.common import (
    PairDecision,
    PairResolutionRun,
    call_markdown_with_parse_retries,
)
from experience_control.selection.parser import parse_pair_decision


class PairResolver:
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

    @staticmethod
    def should_trigger(
        task: TaskBrief,
        pending_candidates: Sequence[MemoryBundle],
        *,
        current_set_sufficient: bool,
        remaining_pair_checks: int,
    ) -> tuple[bool, str]:
        if len(pending_candidates) < 2:
            return False, "待组合候选不足两条"
        if not task.unresolved_requirements:
            return False, "任务简报没有未解决信息"
        if current_set_sufficient:
            return False, "当前经验集已足够"
        if remaining_pair_checks <= 0:
            return False, "组合检查预算已用尽"
        return True, "满足按需组合触发条件"

    def resolve(
        self,
        task: TaskBrief,
        selected_bundles: Sequence[MemoryBundle],
        pending_candidates: Sequence[MemoryBundle],
        *,
        current_set_sufficient: bool,
        remaining_pair_checks: int,
        remaining_model_calls: int,
    ) -> PairResolutionRun:
        triggered, reason = self.should_trigger(
            task,
            pending_candidates,
            current_set_sufficient=current_set_sufficient,
            remaining_pair_checks=remaining_pair_checks,
        )
        if not triggered or remaining_model_calls <= 0:
            if triggered:
                reason = "大模型调用预算已用尽"
            return PairResolutionRun(False, reason, ())

        top_candidates = tuple(pending_candidates[:4])
        candidate_pairs = tuple(combinations(top_candidates, 2))[:6]
        decisions: list[PairDecision] = []
        model_calls = 0
        check_limit = min(6, remaining_pair_checks)
        for left, right in candidate_pairs[:check_limit]:
            available_calls = remaining_model_calls - model_calls
            if available_calls <= 0:
                break
            prompt = self._prompt(task, selected_bundles, left, right)
            pair_ids = (left.memory_id, right.memory_id)
            parsed = call_markdown_with_parse_retries(
                self.model,
                system_prompt=(
                    "你是按需经验组合检查器，只判断给定的两条经验是否必须联合使用。"
                    "绝不直接回答问题，严格输出中文自然语言 Markdown。"
                ),
                user_prompt=prompt,
                parser=lambda raw, ids=pair_ids: parse_pair_decision(
                    raw, candidate_ids=ids
                ),
                temperature=self.temperature,
                max_retries=self.max_parse_retries,
                max_attempts=available_calls,
            )
            decision = parsed.value
            decision = PairDecision(
                candidate_ids=decision.candidate_ids,
                include_together=decision.include_together,
                continue_checking=decision.continue_checking,
                reason=decision.reason,
                resolved_information=decision.resolved_information,
                missing_information=decision.missing_information,
                raw_markdown=decision.raw_markdown,
                raw_attempts=parsed.raw_attempts,
            )
            decisions.append(decision)
            model_calls += decision.model_call_count
            if decision.include_together or not decision.continue_checking:
                break
        return PairResolutionRun(True, reason, tuple(decisions))

    @staticmethod
    def _prompt(
        task: TaskBrief,
        selected_bundles: Sequence[MemoryBundle],
        left: MemoryBundle,
        right: MemoryBundle,
    ) -> str:
        selected = (
            "\n\n".join(render_memory_card(bundle) for bundle in selected_bundles)
            or "当前尚未选择经验。"
        )
        return f"""# 任务简报

{render_task_brief(task)}

# 当前已经选择的经验

{selected}

# 本次检查的候选对

{render_memory_card(left)}

{render_memory_card(right)}

# 判断要求

只判断这两条候选是否互补到必须联合纳入。若单条已经足够、两条冗余或含误导信息，则排除这一组合。
不得检查其他组合，不得回答当前问题，也不得推测标准答案。

# 输出格式

处理：联合纳入或排除
联合经验：联合纳入时填写两个经验 ID；排除时填写“无”
是否继续检查候选：是或否

理由：一句具体理由
解决的信息：联合后解决什么；没有则写“无”
仍缺信息：还缺什么；没有则写“无”
"""
