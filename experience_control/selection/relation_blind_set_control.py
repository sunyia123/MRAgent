from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from experience_control.core.context import ContextState
from experience_control.core.models import CandidatePool, MemoryBundle, OnlineTask
from experience_control.prompts.contracts import PromptContract, build_prompt_contract
from experience_control.prompts.locale import markdown_repair_instruction
from experience_control.rendering.memory_card import render_memory_card
from experience_control.selection.common import call_markdown_with_parse_retries
from experience_control.selection.contextual_set_selector import ContextualSetSelectionRun
from experience_control.selection.set_parser import (
    RelationBlindScore,
    parse_relation_blind_scores,
)
from experience_control.selection.token_counter import fixed_token_count


PROMPT_VERSION = "contextual-relation-blind-control-v1"


@dataclass(frozen=True)
class RelationBlindSetRun:
    triggered: bool
    trigger_reasons: tuple[str, ...]
    selected_bundles: tuple[MemoryBundle, ...]
    scores: tuple[RelationBlindScore, ...]
    raw_attempts: tuple[str, ...]
    contract: PromptContract | None
    prompt_version: str = PROMPT_VERSION

    @property
    def model_call_count(self) -> int:
        return len(self.raw_attempts)

    def to_dict(self) -> dict[str, object]:
        return {
            "triggered": self.triggered,
            "trigger_reasons": list(self.trigger_reasons),
            "selected_memory_ids": [bundle.memory_id for bundle in self.selected_bundles],
            "scores": [score.__dict__ for score in self.scores],
            "raw_attempts": list(self.raw_attempts),
            "model_call_count": self.model_call_count,
            "prompt_version": self.prompt_version,
            "prompt_contract_version": None if self.contract is None else self.contract.version,
        }


def _fits(
    selected: Sequence[MemoryBundle],
    candidate: MemoryBundle,
    *,
    max_selected_memories: int,
    max_selected_tokens: int,
    locale: str,
) -> bool:
    merged = (*selected, candidate)
    return len(merged) <= max_selected_memories and sum(
        fixed_token_count(render_memory_card(bundle, locale=locale))
        for bundle in merged
    ) <= max_selected_tokens


class RelationBlindSetControl:
    def __init__(self, model, *, temperature: float = 0.1, max_parse_retries: int = 2):
        self.model = model
        self.temperature = temperature
        self.max_parse_retries = max_parse_retries

    def _run(
        self,
        task: OnlineTask,
        context: ContextState,
        pool: CandidatePool,
        *,
        initial_memory_ids: Sequence[str],
        trigger_reasons: Sequence[str],
        max_selected_memories: int,
        max_selected_tokens: int,
    ) -> RelationBlindSetRun:
        candidates = tuple(pool.candidates)
        contract = build_prompt_contract(
            "relation_blind",
            locale=context.language,
            values={
                "question": task.question,
                "temporal_anchor": context.temporal_anchor or "not provided",
                "candidates": "\n\n".join(
                    render_memory_card(bundle, locale=context.language)
                    for bundle in candidates
                ),
                "initial_set": ", ".join(initial_memory_ids) or "None",
            },
        )
        parsed = call_markdown_with_parse_retries(
            self.model,
            system_prompt=contract.system_prompt,
            user_prompt=contract.user_prompt,
            parser=lambda markdown: parse_relation_blind_scores(
                markdown,
                locale=context.language,
                expected_memory_ids=[bundle.memory_id for bundle in candidates],
            ),
            temperature=self.temperature,
            max_retries=self.max_parse_retries,
            retry_instruction=lambda error: markdown_repair_instruction(
                context.language, error
            ),
        )
        score_by_id = {score.memory_id: score.score for score in parsed.value}
        order = sorted(
            enumerate(candidates),
            key=lambda item: (-score_by_id[item[1].memory_id], item[0]),
        )
        sufficient = [bundle for _, bundle in order if score_by_id[bundle.memory_id] == 3]
        selected = []
        iterable = sufficient[:1] if sufficient else [
            bundle for _, bundle in order if score_by_id[bundle.memory_id] > 0
        ]
        for candidate in iterable:
            if _fits(
                selected,
                candidate,
                max_selected_memories=max_selected_memories,
                max_selected_tokens=max_selected_tokens,
                locale=context.language,
            ):
                selected.append(candidate)
        return RelationBlindSetRun(
            True,
            tuple(trigger_reasons),
            tuple(selected),
            parsed.value,
            parsed.raw_attempts,
            contract,
        )

    def select(
        self,
        task: OnlineTask,
        context: ContextState,
        pool: CandidatePool,
        *,
        max_selected_memories: int = 4,
        max_selected_tokens: int = 2048,
    ) -> RelationBlindSetRun:
        return self._run(
            task,
            context,
            pool,
            initial_memory_ids=(),
            trigger_reasons=("relation_blind_batch_baseline",),
            max_selected_memories=max_selected_memories,
            max_selected_tokens=max_selected_tokens,
        )

    def verify(
        self,
        task: OnlineTask,
        context: ContextState,
        pool: CandidatePool,
        base: ContextualSetSelectionRun,
        *,
        max_selected_memories: int = 4,
        max_selected_tokens: int = 2048,
    ) -> RelationBlindSetRun:
        if not base.requires_verification:
            return RelationBlindSetRun(
                False,
                base.verification_reasons,
                base.selected_bundles,
                (),
                (),
                None,
            )
        return self._run(
            task,
            context,
            pool,
            initial_memory_ids=base.result.selected_memory_ids,
            trigger_reasons=base.verification_reasons,
            max_selected_memories=max_selected_memories,
            max_selected_tokens=max_selected_tokens,
        )


__all__ = ["PROMPT_VERSION", "RelationBlindSetControl", "RelationBlindSetRun"]
