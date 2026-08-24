from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Sequence

from experience_control.context.renderer import render_context
from experience_control.core.context import ContextState
from experience_control.core.models import CandidatePool, MemoryBundle, OnlineTask
from experience_control.core.usage_rules import RuleMatch, SetVerificationResult
from experience_control.prompts.contracts import PromptContract, build_prompt_contract
from experience_control.prompts.locale import markdown_repair_instruction
from experience_control.rendering.memory_card import render_memory_card
from experience_control.rules.renderer import render_rule_matches
from experience_control.selection.common import call_markdown_with_parse_retries
from experience_control.selection.common import MarkdownParseFailure
from experience_control.selection.contextual_set_selector import ContextualSetSelectionRun
from experience_control.selection.set_parser import parse_set_verification


PROMPT_VERSION = "contextual-set-verifier-v2"


@dataclass(frozen=True)
class ContextualSetVerificationRun:
    triggered: bool
    trigger_reasons: tuple[str, ...]
    result: SetVerificationResult
    selected_bundles: tuple[MemoryBundle, ...]
    raw_attempts: tuple[str, ...]
    contract: PromptContract | None
    fallback_reason: str | None = None
    prompt_version: str = PROMPT_VERSION

    @property
    def model_call_count(self) -> int:
        return len(self.raw_attempts)

    def to_dict(self) -> dict[str, object]:
        return {
            "triggered": self.triggered,
            "trigger_reasons": list(self.trigger_reasons),
            "result": {
                **self.result.__dict__,
                "relation_claims": [asdict(claim) for claim in self.result.relation_claims],
            },
            "raw_attempts": list(self.raw_attempts),
            "model_call_count": self.model_call_count,
            "prompt_version": self.prompt_version,
            "prompt_contract_version": None if self.contract is None else self.contract.version,
            "fallback_reason": self.fallback_reason,
        }


class ContextualSetVerifier:
    def __init__(self, model, *, temperature: float = 0.1, max_parse_retries: int = 2):
        self.model = model
        self.temperature = temperature
        self.max_parse_retries = max_parse_retries

    @staticmethod
    def unchanged(base: ContextualSetSelectionRun) -> ContextualSetVerificationRun:
        result = SetVerificationResult(
            conclusion="keep",
            selected_memory_ids=base.result.selected_memory_ids,
            removed_memory_ids=(),
            added_memory_ids=(),
            replacement_pairs=(),
            relation_claims=base.result.relation_claims,
            sufficiency=base.result.sufficiency,
            confidence=base.result.confidence,
            missing_information=base.result.missing_information,
            raw_markdown="",
        )
        return ContextualSetVerificationRun(
            False,
            base.verification_reasons,
            result,
            base.selected_bundles,
            (),
            None,
        )

    def verify(
        self,
        task: OnlineTask,
        context: ContextState,
        pool: CandidatePool,
        matched_rules: Sequence[RuleMatch],
        base: ContextualSetSelectionRun,
        *,
        max_selected_memories: int = 4,
        max_selected_tokens: int = 2048,
        max_relation_claims: int = 4,
    ) -> ContextualSetVerificationRun:
        if not base.requires_verification:
            return self.unchanged(base)
        selected_ids = set(base.result.selected_memory_ids)
        relation_text = "\n".join(
            f"- {', '.join(claim.participant_memory_ids)}: {claim.relation_type} "
            f"({claim.confidence:.2f}) — {claim.rationale}"
            for claim in base.result.relation_claims
        ) or "- None"
        contract = build_prompt_contract(
            "verifier",
            locale=context.language,
            values={
                "question": task.question,
                "context": render_context(context),
                "initial_set": "\n\n".join(
                    render_memory_card(bundle, locale=context.language)
                    for bundle in base.selected_bundles
                ) or ("- 无" if context.language == "zh-CN" else "- None"),
                "initial_relations": relation_text,
                "unselected_candidates": "\n\n".join(
                    render_memory_card(bundle, locale=context.language)
                    for bundle in pool.candidates
                    if bundle.memory_id not in selected_ids
                ) or "- None",
                "matched_rules": render_rule_matches(
                    matched_rules, locale=context.language
                ),
            },
        )
        try:
            parsed = call_markdown_with_parse_retries(
                self.model,
                system_prompt=contract.system_prompt,
                user_prompt=contract.user_prompt,
                parser=lambda markdown: parse_set_verification(
                    markdown,
                    locale=context.language,
                    candidates=pool.candidates,
                    initial_memory_ids=base.result.selected_memory_ids,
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
        except MarkdownParseFailure as error:
            if not error.parse_errors or not all(
                "selected set exceeds the memory-count budget" in message
                for message in error.parse_errors
            ):
                raise
            result = SetVerificationResult(
                conclusion="keep",
                selected_memory_ids=base.result.selected_memory_ids,
                removed_memory_ids=(),
                added_memory_ids=(),
                replacement_pairs=(),
                relation_claims=base.result.relation_claims,
                sufficiency=base.result.sufficiency,
                confidence=base.result.confidence,
                missing_information=base.result.missing_information,
                raw_markdown=error.raw_attempts[-1],
            )
            return ContextualSetVerificationRun(
                True,
                base.verification_reasons,
                result,
                base.selected_bundles,
                error.raw_attempts,
                contract,
                "over_budget_retained_initial_set",
            )
        by_id = {bundle.memory_id: bundle for bundle in pool.candidates}
        selected = tuple(by_id[memory_id] for memory_id in parsed.value.selected_memory_ids)
        return ContextualSetVerificationRun(
            True,
            base.verification_reasons,
            parsed.value,
            selected,
            parsed.raw_attempts,
            contract,
        )


__all__ = [
    "PROMPT_VERSION",
    "ContextualSetVerificationRun",
    "ContextualSetVerifier",
]
