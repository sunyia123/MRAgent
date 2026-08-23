from __future__ import annotations

from typing import Iterable, Sequence

from experience_control.core.usage_rules import (
    RuleUpdateResult,
    SetContributionReview,
    ValidationEvidence,
)
from experience_control.feedback.set_rule_proposer import SetRuleProposer
from experience_control.feedback.set_rule_proposer import RuleProposalBundle
from experience_control.rules.consolidator import RuleConsolidator


class RuleUpdatePolicy:
    """Apply bounded, local rule updates after one set-level review."""

    def __init__(
        self,
        consolidator: RuleConsolidator,
        *,
        proposer: SetRuleProposer | None = None,
    ):
        self.consolidator = consolidator
        self.proposer = proposer or SetRuleProposer()

    def update(
        self,
        review: SetContributionReview,
        *,
        task_id: str,
        selected_memory_ids: Sequence[str],
        locale: str,
        forbidden_texts: Iterable[str],
        evidence: Sequence[ValidationEvidence] = (),
    ) -> RuleUpdateResult:
        proposals = self.proposer.propose(
            review,
            task_id=task_id,
            selected_memory_ids=selected_memory_ids,
            locale=locale,
            forbidden_texts=forbidden_texts,
        )
        return self.apply_proposals(
            proposals,
            task_id=task_id,
            evidence=evidence,
        )

    def apply_proposals(
        self,
        proposals: RuleProposalBundle,
        *,
        task_id: str,
        evidence: Sequence[ValidationEvidence] = (),
    ) -> RuleUpdateResult:
        """Persist already-normalized proposals after sparse local validation."""

        return self.consolidator.consolidate(
            proposals.rules,
            task_id=task_id,
            texts=proposals.texts,
            evidence=evidence,
        )


__all__ = ["RuleUpdatePolicy"]
