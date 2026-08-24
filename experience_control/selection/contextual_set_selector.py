from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Sequence

from experience_control.context.renderer import render_context
from experience_control.core.context import ContextState
from experience_control.core.models import CandidatePool, MemoryBundle, OnlineTask
from experience_control.core.usage_rules import RuleMatch, SetSelectionResult
from experience_control.prompts.contracts import PromptContract, build_prompt_contract
from experience_control.prompts.locale import markdown_repair_instruction
from experience_control.rendering.memory_card import render_memory_card
from experience_control.rules.renderer import render_rule_matches
from experience_control.selection.common import call_markdown_with_parse_retries
from experience_control.selection.set_parser import parse_set_selection


PROMPT_VERSION = "contextual-set-selector-v2"


@dataclass(frozen=True)
class ContextualSetSelectionRun:
    result: SetSelectionResult
    selected_bundles: tuple[MemoryBundle, ...]
    verification_reasons: tuple[str, ...]
    raw_attempts: tuple[str, ...]
    contract: PromptContract
    prompt_version: str = PROMPT_VERSION

    @property
    def requires_verification(self) -> bool:
        return bool(self.verification_reasons)

    @property
    def model_call_count(self) -> int:
        return len(self.raw_attempts)

    def to_dict(self) -> dict[str, object]:
        return {
            "selected_memory_ids": list(self.result.selected_memory_ids),
            "sufficiency": self.result.sufficiency,
            "confidence": self.result.confidence,
            "relation_claims": [asdict(claim) for claim in self.result.relation_claims],
            "matched_rule_ids": list(self.result.matched_rule_ids),
            "missing_information": list(self.result.missing_information),
            "unique_contributions": [
                {"memory_id": memory_id, "contribution": contribution}
                for memory_id, contribution in self.result.unique_contributions
            ],
            "recommend_verification": self.result.recommend_verification,
            "verification_reason": self.result.verification_reason,
            "verification_reasons": list(self.verification_reasons),
            "raw_markdown": self.result.raw_markdown,
            "raw_attempts": list(self.raw_attempts),
            "model_call_count": self.model_call_count,
            "prompt_version": self.prompt_version,
            "prompt_contract_version": self.contract.version,
            "locale": self.contract.locale,
        }


class ContextualSetSelector:
    def __init__(
        self,
        model,
        *,
        temperature: float = 0.1,
        max_parse_retries: int = 2,
        confidence_threshold: float = 0.7,
    ):
        self.model = model
        self.temperature = temperature
        self.max_parse_retries = max_parse_retries
        self.confidence_threshold = confidence_threshold

    @staticmethod
    def render_contract(
        task: OnlineTask,
        context: ContextState,
        pool: CandidatePool,
        matched_rules: Sequence[RuleMatch],
        *,
        max_selected_memories: int,
        max_selected_tokens: int,
        max_relation_claims: int,
        require_minimal_set: bool,
        show_context: bool = True,
        show_matched_rules: bool = True,
    ) -> PromptContract:
        candidates = tuple(pool.candidates)
        return build_prompt_contract(
            "selector",
            locale=context.language,
            values={
                "question": task.question,
                "context": (
                    render_context(context)
                    if show_context
                    else (
                        "Not provided in this condition."
                        if context.language == "en-US"
                        else "本条件不提供。"
                    )
                ),
                "candidates": "\n\n".join(
                    render_memory_card(bundle, locale=context.language)
                    for bundle in candidates
                ),
                "matched_rules": (
                    render_rule_matches(matched_rules, locale=context.language)
                    if show_matched_rules
                    else (
                        "Not provided in this condition."
                        if context.language == "en-US"
                        else "本条件不提供。"
                    )
                ),
                "selection_objective": (
                    "Choose the smallest sufficient set."
                    if require_minimal_set and context.language == "en-US"
                    else "选择最小充分经验集合。"
                    if require_minimal_set
                    else "Choose any sufficient set within the fixed budgets; minimality is disabled for this ablation."
                    if context.language == "en-US"
                    else "在固定预算内选择任意充分集合；本消融不要求最小化。"
                ),
                "max_selected_memories": max_selected_memories,
                "max_selected_tokens": max_selected_tokens,
                "max_relation_claims": max_relation_claims,
            },
        )

    def select(
        self,
        task: OnlineTask,
        context: ContextState,
        pool: CandidatePool,
        matched_rules: Sequence[RuleMatch],
        *,
        max_selected_memories: int = 4,
        max_selected_tokens: int = 2048,
        max_relation_claims: int = 4,
        require_minimal_set: bool = True,
        show_context: bool = True,
        show_matched_rules: bool = True,
    ) -> ContextualSetSelectionRun:
        candidates = tuple(pool.candidates)
        contract = self.render_contract(
            task,
            context,
            pool,
            matched_rules,
            max_selected_memories=max_selected_memories,
            max_selected_tokens=max_selected_tokens,
            max_relation_claims=max_relation_claims,
            require_minimal_set=require_minimal_set,
            show_context=show_context,
            show_matched_rules=show_matched_rules,
        )
        allowed_rule_ids = tuple(match.rule.rule_id for match in matched_rules)
        parsed = call_markdown_with_parse_retries(
            self.model,
            system_prompt=contract.system_prompt,
            user_prompt=contract.user_prompt,
            parser=lambda markdown: parse_set_selection(
                markdown,
                locale=context.language,
                candidates=candidates,
                matched_rule_ids=allowed_rule_ids,
                max_selected_memories=max_selected_memories,
                max_selected_tokens=max_selected_tokens,
                max_relation_claims=max_relation_claims,
            ),
            temperature=self.temperature,
            max_retries=self.max_parse_retries,
            retry_instruction=lambda error: markdown_repair_instruction(
                context.language, error
            ),
        )
        result = parsed.value
        by_id = {bundle.memory_id: bundle for bundle in candidates}
        selected = tuple(by_id[memory_id] for memory_id in result.selected_memory_ids)
        reasons = []
        if len(selected) >= 2:
            reasons.append("selected_multiple")
        if any(
            claim.relation_type in {
                "complementary",
                "redundant",
                "replacement",
                "conflicting",
            }
            for claim in result.relation_claims
        ):
            reasons.append("relation_declared")
        if result.confidence < self.confidence_threshold:
            reasons.append("low_confidence")
        if result.sufficiency != "sufficient" or result.missing_information:
            reasons.append("information_gap")
        if result.recommend_verification:
            reasons.append("model_recommended")
        selected_ids = set(result.selected_memory_ids)
        if any(
            match.rule.status == "validated"
            and match.rule.action in {"avoid", "replace", "downweight"}
            and selected_ids.intersection(
                participant.memory_id for participant in match.rule.participants
            )
            for match in matched_rules
        ):
            reasons.append("matched_rule_conflict")
        return ContextualSetSelectionRun(
            result=result,
            selected_bundles=selected,
            verification_reasons=tuple(dict.fromkeys(reasons)),
            raw_attempts=parsed.raw_attempts,
            contract=contract,
        )


__all__ = [
    "PROMPT_VERSION",
    "ContextualSetSelectionRun",
    "ContextualSetSelector",
]
