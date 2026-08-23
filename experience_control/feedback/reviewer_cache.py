from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Mapping, Sequence

from experience_control.core.context import ContextState
from experience_control.core.models import MemoryBundle, OnlineTask, ReaderResult
from experience_control.core.usage_rules import (
    ConditionalUsageRule,
    MemberAttribution,
    RelationAttribution,
    RelationClaim,
    RuleCondition,
    SetContributionReview,
)
from experience_control.feedback.set_contribution_reviewer import (
    CONTEXTUAL_PROMPT_VERSION,
    ReviewFeatures,
    SetContributionReviewer,
)
from experience_control.prompts.concepts import CONCEPT_CONTRACT_VERSION
from experience_control.prompts.contracts import PROMPT_CONTRACT_VERSION
from experience_control.rendering.memory_card import render_memory_card


@dataclass(frozen=True)
class CachedSetContributionReview:
    review: SetContributionReview
    cache_key: str
    cached: bool


def _hash(value: object) -> str:
    payload = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _review_from_dict(value: Mapping[str, object]) -> SetContributionReview:
    members = tuple(
        MemberAttribution(
            memory_id=str(item["memory_id"]),
            label=item["label"],
            confidence=item["confidence"],
            evidence_sufficient=bool(item["evidence_sufficient"]),
            rationale=str(item["rationale"]),
            applicable_context=tuple(
                RuleCondition.from_dict(condition)
                for condition in item.get("applicable_context", ())
            ),
            inapplicable_context=tuple(
                RuleCondition.from_dict(condition)
                for condition in item.get("inapplicable_context", ())
            ),
            usage_guidance=str(item["usage_guidance"]),
        )
        for item in value.get("member_attributions", ())
    )
    relations = tuple(
        RelationAttribution(
            participant_memory_ids=tuple(item["participant_memory_ids"]),
            relation_type=item["relation_type"],
            assessment=item["assessment"],
            confidence=item["confidence"],
            rationale=str(item["rationale"]),
            applicable_context=tuple(
                RuleCondition.from_dict(condition)
                for condition in item.get("applicable_context", ())
            ),
            requested_validation=item["requested_validation"],
        )
        for item in value.get("relation_attributions", ())
    )
    return SetContributionReview(
        members,
        relations,
        tuple(
            ConditionalUsageRule.from_dict(item)
            for item in value.get("proposed_rules", ())
        ),
        str(value.get("raw_markdown", "")),
        tuple(value.get("raw_attempts", ())),
        str(value.get("prompt_version", CONTEXTUAL_PROMPT_VERSION)),
    )


class ContentCachedSetContributionReviewer:
    def __init__(
        self,
        model,
        cache_path: str | Path,
        *,
        model_id: str,
        temperature: float = 0.1,
        max_parse_retries: int = 2,
    ):
        self.model = model
        self.cache_path = Path(cache_path)
        self.model_id = model_id
        self.temperature = temperature
        self.max_parse_retries = max_parse_retries

    def _key(
        self,
        question: str,
        context: ContextState,
        bundles: Sequence[MemoryBundle],
        relation_claims: Sequence[RelationClaim],
        reader_result: ReaderResult,
        result_correct: bool,
        features: ReviewFeatures,
        max_proposed_rules: int,
    ) -> tuple[str, dict[str, object]]:
        ordered = tuple(sorted(bundles, key=lambda bundle: bundle.memory_id))
        payload = {
            "question_hash": _hash(question),
            "context_hash": context.context_hash(),
            "selected_set_hash": _hash(
                {
                    "ids": [bundle.memory_id for bundle in ordered],
                    "text": [
                        render_memory_card(bundle, locale=context.language)
                        for bundle in ordered
                    ],
                }
            ),
            "relation_claim_hash": _hash([asdict(claim) for claim in relation_claims]),
            "reader_result_hash": _hash(asdict(reader_result)),
            "outcome_hash": _hash({"correct": result_correct}),
            "reviewer_model": self.model_id,
            "reviewer_prompt_version": CONTEXTUAL_PROMPT_VERSION,
            "prompt_contract_version": PROMPT_CONTRACT_VERSION,
            "concept_contract_version": CONCEPT_CONTRACT_VERSION,
            "temperature": self.temperature,
            "language": context.language,
            "review_features": asdict(features),
            "max_proposed_rules": max_proposed_rules,
        }
        return _hash(payload), payload

    def _cached(self, cache_key: str) -> SetContributionReview | None:
        if not self.cache_path.exists():
            return None
        with self.cache_path.open(encoding="utf-8") as stream:
            for line in stream:
                if not line.strip():
                    continue
                record = json.loads(line)
                if record["cache_key"] == cache_key:
                    return _review_from_dict(record["review"])
        return None

    def review(
        self,
        task: OnlineTask,
        context: ContextState,
        bundles: Sequence[MemoryBundle],
        reader_result: ReaderResult,
        *,
        result_correct: bool,
        relation_claims: Sequence[RelationClaim] = (),
        max_proposed_rules: int = 3,
        features: ReviewFeatures | None = None,
    ) -> CachedSetContributionReview:
        actual_features = features or ReviewFeatures()
        cache_key, payload = self._key(
            task.question,
            context,
            bundles,
            relation_claims,
            reader_result,
            result_correct,
            actual_features,
            max_proposed_rules,
        )
        cached = self._cached(cache_key)
        if cached is not None:
            return CachedSetContributionReview(cached, cache_key, True)
        review = SetContributionReviewer(
            self.model,
            temperature=self.temperature,
            max_parse_retries=self.max_parse_retries,
        ).review_contextual(
            task,
            context,
            bundles,
            reader_result,
            result_correct=result_correct,
            relation_claims=relation_claims,
            max_proposed_rules=max_proposed_rules,
            features=actual_features,
        )
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        with self.cache_path.open("a", encoding="utf-8", newline="\n") as output:
            output.write(
                json.dumps(
                    {
                        "cache_key": cache_key,
                        "input": payload,
                        "review": review.canonical_dict(),
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                )
                + "\n"
            )
            output.flush()
        return CachedSetContributionReview(review, cache_key, False)


__all__ = [
    "CachedSetContributionReview",
    "ContentCachedSetContributionReviewer",
]
