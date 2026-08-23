from __future__ import annotations

from dataclasses import dataclass

from experience_control.core.models import CandidatePool, MemoryBundle, TaskBrief
from experience_control.rendering.memory_card import render_memory_card
from experience_control.selection.batch_pointwise_scorer import (
    BatchPointwiseRun,
    BatchPointwiseScorer,
)
from experience_control.selection.set_selector import SetSelectionRun
from experience_control.selection.token_counter import fixed_token_count


PROMPT_VERSION = "relation-blind-set-control-v1"


@dataclass(frozen=True)
class SetControlVerificationRun:
    triggered: bool
    trigger_reasons: tuple[str, ...]
    selected_bundles: tuple[MemoryBundle, ...]
    scoring_run: BatchPointwiseRun | None

    @property
    def model_call_count(self) -> int:
        return 0 if self.scoring_run is None else self.scoring_run.model_call_count

    @property
    def selected_token_count(self) -> int:
        return sum(
            fixed_token_count(render_memory_card(bundle))
            for bundle in self.selected_bundles
        )

    def to_dict(self) -> dict:
        return {
            "mode": "relation_blind_set_control",
            "triggered": self.triggered,
            "trigger_reasons": list(self.trigger_reasons),
            "selected_memory_ids": [
                bundle.memory_id for bundle in self.selected_bundles
            ],
            "model_call_count": self.model_call_count,
            "selected_token_count": self.selected_token_count,
            "scoring_run": (
                None if self.scoring_run is None else self.scoring_run.to_dict()
            ),
            "prompt_version": PROMPT_VERSION,
        }


class SetControlVerifier:
    def __init__(
        self, model, *, temperature: float = 0.1, max_parse_retries: int = 2
    ):
        self.scorer = BatchPointwiseScorer(
            model,
            temperature=temperature,
            max_parse_retries=max_parse_retries,
            prompt_version=PROMPT_VERSION,
        )

    def verify(
        self,
        task: TaskBrief,
        pool: CandidatePool,
        base: SetSelectionRun,
        *,
        max_selected_items: int,
        max_selected_tokens: int,
    ) -> SetControlVerificationRun:
        if not base.requires_verification:
            return SetControlVerificationRun(
                False, base.verification_reasons, base.selected_bundles, None
            )
        scoring = self.scorer.score(
            task,
            pool,
            max_selected_items=max_selected_items,
            max_selected_tokens=max_selected_tokens,
            context_selected_ids=[
                bundle.memory_id for bundle in base.selected_bundles
            ],
        )
        return SetControlVerificationRun(
            True,
            base.verification_reasons,
            scoring.selected_bundles,
            scoring,
        )


__all__ = [
    "PROMPT_VERSION",
    "SetControlVerificationRun",
    "SetControlVerifier",
]
