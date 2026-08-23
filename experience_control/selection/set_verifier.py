from __future__ import annotations

from dataclasses import dataclass

from experience_control.core.models import CandidatePool, MemoryBundle, TaskBrief
from experience_control.rendering.memory_card import render_memory_card
from experience_control.selection.common import call_markdown_with_parse_retries
from experience_control.selection.set_selector import (
    SetRelationClaim,
    SetSelectionRun,
    parse_set_selection,
)
from experience_control.selection.token_counter import fixed_token_count


PROMPT_VERSION = "relation-aware-set-verifier-v1"


@dataclass(frozen=True)
class SetVerificationRun:
    triggered: bool
    trigger_reasons: tuple[str, ...]
    selected_bundles: tuple[MemoryBundle, ...]
    removed_memory_ids: tuple[str, ...]
    added_memory_ids: tuple[str, ...]
    sufficiency: str
    confidence: float
    reason: str
    relations: tuple[SetRelationClaim, ...]
    missing_information: str
    raw_markdown: str
    raw_attempts: tuple[str, ...]
    prompt_version: str = PROMPT_VERSION

    @property
    def model_call_count(self) -> int:
        return len(self.raw_attempts)

    @property
    def selected_token_count(self) -> int:
        return sum(
            fixed_token_count(render_memory_card(bundle))
            for bundle in self.selected_bundles
        )

    def to_dict(self) -> dict:
        return {
            "mode": "relation_aware_set_verification",
            "triggered": self.triggered,
            "trigger_reasons": list(self.trigger_reasons),
            "selected_memory_ids": [
                bundle.memory_id for bundle in self.selected_bundles
            ],
            "removed_memory_ids": list(self.removed_memory_ids),
            "added_memory_ids": list(self.added_memory_ids),
            "sufficiency": self.sufficiency,
            "confidence": self.confidence,
            "reason": self.reason,
            "relations": [relation.__dict__ for relation in self.relations],
            "missing_information": self.missing_information,
            "raw_markdown": self.raw_markdown,
            "raw_attempts": list(self.raw_attempts),
            "model_call_count": self.model_call_count,
            "selected_token_count": self.selected_token_count,
            "prompt_version": self.prompt_version,
        }


class SetVerifier:
    def __init__(
        self, model, *, temperature: float = 0.1, max_parse_retries: int = 2
    ):
        self.model = model
        self.temperature = temperature
        self.max_parse_retries = max_parse_retries

    @staticmethod
    def unchanged(base: SetSelectionRun) -> SetVerificationRun:
        return SetVerificationRun(
            False,
            base.verification_reasons,
            base.selected_bundles,
            (),
            (),
            base.sufficiency,
            base.confidence,
            "未触发集合验证",
            base.relations,
            base.missing_information,
            "",
            (),
        )

    def verify(
        self,
        task: TaskBrief,
        pool: CandidatePool,
        base: SetSelectionRun,
        *,
        max_selected_items: int,
        max_selected_tokens: int,
    ) -> SetVerificationRun:
        if not base.requires_verification:
            return self.unchanged(base)
        cards = "\n\n".join(render_memory_card(bundle) for bundle in pool.candidates)
        selected = ", ".join(bundle.memory_id for bundle in base.selected_bundles) or "无"
        relations = "\n".join(
            f"- {claim.left_memory_id}"
            + (f" 与 {claim.right_memory_id}" if claim.right_memory_id else "")
            + f"：{claim.relation_type} — {claim.reason}"
            for claim in base.relations
        ) or "无"
        prompt = f"""# 当前问题

{task.raw_question}

# 完整候选集合

{cards}

# L4 拟选集合

{selected}

# L4 关系声明

{relations}

# 验证要求

只进行一次集合充分性验证：检查当前集合是否充分、能否删除冗余经验、
是否遗漏互补经验，以及是否需要替换冲突经验。不得回答问题。

# 输出格式

最终选择：
- M-ID
选择依据：一句具体理由
充分性：充分或不充分
置信度：0.82
关系：
- M1 与 M2：互补 — 一句说明
仍缺信息：无
是否需要复核：否
"""
        parsed = call_markdown_with_parse_retries(
            self.model,
            system_prompt="你是关系感知集合验证器，只验证并修订一个拟选经验集合。",
            user_prompt=prompt,
            parser=lambda raw: parse_set_selection(
                raw,
                candidates=pool.candidates,
                max_selected_items=max_selected_items,
                max_selected_tokens=max_selected_tokens,
            ),
            temperature=self.temperature,
            max_retries=self.max_parse_retries,
        )
        value = parsed.value
        by_id = {bundle.memory_id: bundle for bundle in pool.candidates}
        revised = tuple(by_id[memory_id] for memory_id in value.selected_ids)
        before = {bundle.memory_id for bundle in base.selected_bundles}
        after = set(value.selected_ids)
        return SetVerificationRun(
            True,
            base.verification_reasons,
            revised,
            tuple(bundle.memory_id for bundle in base.selected_bundles if bundle.memory_id not in after),
            tuple(memory_id for memory_id in value.selected_ids if memory_id not in before),
            value.sufficiency,
            value.confidence,
            value.reason,
            value.relations,
            value.missing_information,
            parsed.raw_attempts[-1],
            parsed.raw_attempts,
        )


__all__ = ["PROMPT_VERSION", "SetVerificationRun", "SetVerifier"]
