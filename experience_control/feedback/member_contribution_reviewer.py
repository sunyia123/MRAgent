from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Sequence

from experience_control.core.models import MemoryBundle, ReaderResult, TaskBrief
from experience_control.rendering.memory_card import render_memory_card
from experience_control.selection.common import (
    MarkdownParseError,
    call_markdown_with_parse_retries,
)


PROMPT_VERSION = "longmemeval-member-contribution-reviewer-v1"
LABELS = {"helpful", "no clear effect", "misleading"}
_HEADER = re.compile(r"^##\s+Memory\s+(\S+)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class MemberContributionItem:
    memory_id: str
    label: str
    rationale: str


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
        label = label_match.group(1).strip().casefold() if label_match else ""
        rationale = rationale_match.group(1).strip() if rationale_match else ""
        if label not in LABELS or not rationale:
            raise MarkdownParseError(f"invalid contribution review for {header.group(1)}")
        items.append(MemberContributionItem(header.group(1), label, rationale))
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
        prompt = f"""# Current task

{task.raw_question}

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

Do not answer the task, infer relationships between experiences, propose usage rules, or predict deletion results.

# Fixed output format

## Memory M-ID
Label: helpful | no clear effect | misleading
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
    ) -> MemberContributionReview:
        messages = self.render_messages(
            task,
            bundles,
            reader_result,
            result_correct=result_correct,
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
                "Do not omit any listed ID and do not add other sections."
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
