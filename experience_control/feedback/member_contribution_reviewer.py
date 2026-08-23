from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Sequence

from experience_control.core.context import ContextState
from experience_control.core.models import MemoryBundle, ReaderResult, TaskBrief
from experience_control.rendering.memory_card import render_memory_card
from experience_control.selection.common import (
    MarkdownParseError,
    call_markdown_with_parse_retries,
)


PROMPT_VERSION = "longmemeval-member-contribution-reviewer-v2"
LABELS = {"helpful", "no clear effect", "misleading"}
_HEADER = re.compile(r"^##\s+Memory\s+(\S+)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class MemberContributionItem:
    memory_id: str
    label: str
    rationale: str
    evidence_sufficient: bool = True
    confidence: float = 0.5


@dataclass(frozen=True)
class MemberContributionReview:
    items: tuple[MemberContributionItem, ...]
    raw_markdown: str
    raw_attempts: tuple[str, ...]
    prompt_version: str = PROMPT_VERSION

    @property
    def model_call_count(self) -> int:
        return len(self.raw_attempts)

    def to_dict(self) -> dict[str, object]:
        return {
            "items": [
                {
                    "memory_id": item.memory_id,
                    "label": item.label,
                    "rationale": item.rationale,
                    "evidence_sufficient": item.evidence_sufficient,
                    "confidence": item.confidence,
                }
                for item in self.items
            ],
            "raw_markdown": self.raw_markdown,
            "raw_attempts": list(self.raw_attempts),
            "model_call_count": self.model_call_count,
            "prompt_version": self.prompt_version,
        }


def parse_member_contribution_review(
    markdown: str, expected_memory_ids: Sequence[str]
) -> tuple[MemberContributionItem, ...]:
    headers = list(_HEADER.finditer(markdown))
    items: list[MemberContributionItem] = []
    for index, header in enumerate(headers):
        end = headers[index + 1].start() if index + 1 < len(headers) else len(markdown)
        block = markdown[header.end() : end]
        label_match = re.search(r"^Label:\s*(.+?)\s*$", block, re.MULTILINE)
        rationale_match = re.search(
            r"^Rationale:\s*(.+?)\s*$", block, re.MULTILINE | re.DOTALL
        )
        sufficient_match = re.search(
            r"^Evidence sufficient:\s*(yes|no)\s*$",
            block,
            re.MULTILINE | re.IGNORECASE,
        )
        confidence_match = re.search(
            r"^Confidence:\s*(0(?:\.\d+)?|1(?:\.0+)?)\s*$",
            block,
            re.MULTILINE,
        )
        label = label_match.group(1).strip().casefold() if label_match else ""
        rationale = rationale_match.group(1).strip() if rationale_match else ""
        sufficient = (
            sufficient_match.group(1).casefold() == "yes"
            if sufficient_match
            else None
        )
        confidence = float(confidence_match.group(1)) if confidence_match else None
        if (
            label not in LABELS
            or not rationale
            or sufficient is None
            or confidence is None
        ):
            raise MarkdownParseError(f"invalid contribution review for {header.group(1)}")
        items.append(
            MemberContributionItem(
                header.group(1), label, rationale, sufficient, confidence
            )
        )
    expected = tuple(expected_memory_ids)
    actual = tuple(item.memory_id for item in items)
    if len(set(actual)) != len(actual) or set(actual) != set(expected):
        raise MarkdownParseError(
            "reviewed memory IDs must match the final set exactly"
        )
    return tuple(items)


class MemberContributionReviewer:
    def __init__(self, model, *, temperature: float = 0.1, max_parse_retries: int = 2):
        self.model = model
        self.temperature = temperature
        self.max_parse_retries = max_parse_retries

    @staticmethod
    def render_messages(
        task: TaskBrief,
        bundles: Sequence[MemoryBundle],
        reader_result: ReaderResult,
        *,
        result_correct: bool,
        context_state: ContextState | None = None,
    ) -> list[dict[str, str]]:
        if not bundles:
            raise ValueError("member contribution review requires a non-empty final set")
        cards = "\n\n".join(
            render_memory_card(
                bundle,
                locale="en-US",
                include_usage_metadata=False,
            )
            for bundle in bundles
        )
        context = (
            "Not provided."
            if context_state is None
            else "\n".join(
                (
                    f"Task intent: {context_state.task_intent}",
                    f"Target entities: {', '.join(context_state.target_entities) or 'None'}",
                    f"Temporal anchor: {context_state.temporal_anchor or 'None'}",
                    "Constraints: "
                    + "; ".join(
                        f"{key}={value}"
                        for key, value in context_state.constraints.items()
                    ),
                )
            )
        )
        prompt = f"""# Current task

{task.raw_question}

# Task-environment context

{context}

# Final experience set

{cards}

# Completed Reader trajectory

Answer: {reader_result.answer}
Used experience IDs: {', '.join(reader_result.cited_memory_ids) or 'None'}
Rationale: {reader_result.rationale}
Task result: {'correct' if result_correct else 'wrong'}

# Review instruction

Assess each selected experience exactly once using only its role in the completed trajectory.

- helpful: the experience supplied information that materially supported the answer.
- no clear effect: the trajectory does not show a material positive or negative effect.
- misleading: the experience supplied information that pushed the answer in a wrong direction.

Topical relevance, selection, or citation alone is not evidence of an effect. When the
trajectory and outcome cannot establish a member's effect, mark Evidence sufficient: no,
but still provide the best of the three required labels. A wrong task result alone does not
show which member caused the error.

Do not answer the task, infer relationships between experiences, propose usage rules, or predict deletion results.

# Fixed output format

## Memory M-ID
Label: helpful | no clear effect | misleading
Evidence sufficient: yes | no
Confidence: decimal from 0 to 1
Rationale: one concise trajectory-grounded explanation
"""
        system = (
            "You are a post-task member contribution reviewer. You do not select "
            "experiences, answer the task, infer experience relations, or write rules."
        )
        return [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ]

    def review(
        self,
        task: TaskBrief,
        bundles: Sequence[MemoryBundle],
        reader_result: ReaderResult,
        *,
        result_correct: bool,
        context_state: ContextState | None = None,
    ) -> MemberContributionReview:
        messages = self.render_messages(
            task,
            bundles,
            reader_result,
            result_correct=result_correct,
            context_state=context_state,
        )
        expected = tuple(bundle.memory_id for bundle in bundles)
        parsed = call_markdown_with_parse_retries(
            self.model,
            system_prompt=messages[0]["content"],
            user_prompt=messages[1]["content"],
            parser=lambda value: parse_member_contribution_review(value, expected),
            temperature=self.temperature,
            max_retries=self.max_parse_retries,
            retry_instruction=lambda error: (
                f"The previous response could not be parsed: {error}\n"
                "Return one fixed section for each of these selected memory IDs, "
                f"including unreferenced memories: {', '.join(expected)}. "
                "Each section must include Label, Evidence sufficient, Confidence, "
                "and Rationale. Do not omit any listed ID and do not add other sections."
            ),
        )
        return MemberContributionReview(
            parsed.value,
            parsed.raw_attempts[-1],
            parsed.raw_attempts,
        )


__all__ = [
    "LABELS",
    "PROMPT_VERSION",
    "MemberContributionItem",
    "MemberContributionReview",
    "MemberContributionReviewer",
    "parse_member_contribution_review",
]
