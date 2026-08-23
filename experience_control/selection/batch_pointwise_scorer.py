from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Sequence

from experience_control.core.models import CandidatePool, MemoryBundle, TaskBrief
from experience_control.rendering.memory_card import render_memory_card
from experience_control.selection.common import (
    MarkdownParseError,
    call_markdown_with_parse_retries,
)
from experience_control.selection.token_counter import fixed_token_count


PROMPT_VERSION = "batch-pointwise-relation-blind-v1"
ALLOWED_SCORES = {-1, 0, 1, 2, 3}
_HEADER = re.compile(r"^##\s*记忆\s+(\S+)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class PointwiseScore:
    memory_id: str
    score: int
    reason: str


@dataclass(frozen=True)
class BatchPointwiseRun:
    selected_bundles: tuple[MemoryBundle, ...]
    scores: tuple[PointwiseScore, ...]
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
            "mode": "batch_pointwise_relation_blind",
            "selected_memory_ids": [
                bundle.memory_id for bundle in self.selected_bundles
            ],
            "scores": [asdict(score) for score in self.scores],
            "raw_markdown": self.raw_markdown,
            "raw_attempts": list(self.raw_attempts),
            "model_call_count": self.model_call_count,
            "selected_token_count": self.selected_token_count,
            "prompt_version": self.prompt_version,
        }


def _parse_scores(
    markdown: str, expected_ids: Sequence[str]
) -> tuple[PointwiseScore, ...]:
    if re.search(r"^(?:#{1,6}\s*)?答案\s*[：:]", markdown, re.MULTILINE):
        raise MarkdownParseError("关系盲评分器不得输出答案字段")
    headers = list(_HEADER.finditer(markdown))
    values = []
    for index, header in enumerate(headers):
        end = headers[index + 1].start() if index + 1 < len(headers) else len(markdown)
        block = markdown[header.end() : end]
        score_match = re.search(r"^分值\s*[：:]\s*(-?\d+)\s*$", block, re.MULTILINE)
        reason_match = re.search(r"^理由\s*[：:]\s*(.+?)\s*$", block, re.MULTILINE)
        if not score_match or int(score_match.group(1)) not in ALLOWED_SCORES:
            raise MarkdownParseError(f"{header.group(1)} 缺少合法分值")
        if not reason_match or not reason_match.group(1).strip():
            raise MarkdownParseError(f"{header.group(1)} 缺少理由")
        values.append(
            PointwiseScore(
                header.group(1),
                int(score_match.group(1)),
                reason_match.group(1).strip(),
            )
        )
    actual = tuple(value.memory_id for value in values)
    expected = tuple(expected_ids)
    if len(set(actual)) != len(actual) or set(actual) != set(expected):
        raise MarkdownParseError(
            f"评分必须覆盖每个候选恰好一次：{actual} != {expected}"
        )
    return tuple(values)


def _fits(
    selected: Sequence[MemoryBundle],
    candidate: MemoryBundle,
    *,
    max_items: int,
    max_tokens: int,
) -> bool:
    merged = tuple(selected) + (candidate,)
    return len(merged) <= max_items and sum(
        fixed_token_count(render_memory_card(bundle)) for bundle in merged
    ) <= max_tokens


class BatchPointwiseScorer:
    def __init__(
        self,
        model,
        *,
        temperature: float = 0.1,
        max_parse_retries: int = 2,
        prompt_version: str = PROMPT_VERSION,
    ):
        self.model = model
        self.temperature = temperature
        self.max_parse_retries = max_parse_retries
        self.prompt_version = prompt_version

    def score(
        self,
        task: TaskBrief,
        pool: CandidatePool,
        *,
        max_selected_items: int,
        max_selected_tokens: int,
        context_selected_ids: Sequence[str] = (),
    ) -> BatchPointwiseRun:
        candidates = tuple(pool.candidates)
        cards = "\n\n".join(render_memory_card(bundle) for bundle in candidates)
        context = ", ".join(context_selected_ids) or "无"
        prompt = f"""# 当前问题

{task.raw_question}

# 问题时间

{task.temporal_anchor or '未提供'}

# 待评分候选

{cards}

# 已有拟选标记

{context}

# 评分要求

一次性覆盖全部候选，但每条候选必须只根据当前问题独立评分。不得比较候选，
不得分析互补、冗余、替代或冲突关系，不得回答问题。

分值固定为：3=独立充分，2=明确有用，1=相关但单独不足，
0=无关或无新增信息，-1=可能误导。

# 输出格式

## 记忆 M-ID
分值：3
理由：一句具体理由
"""
        parsed = call_markdown_with_parse_retries(
            self.model,
            system_prompt=(
                "你是关系盲批量经验评分器。一次读取全部候选，但必须逐条独立评分，"
                "禁止分析候选之间的任何关系。"
            ),
            user_prompt=prompt,
            parser=lambda raw: _parse_scores(
                raw, [bundle.memory_id for bundle in candidates]
            ),
            temperature=self.temperature,
            max_retries=self.max_parse_retries,
        )
        by_id = {bundle.memory_id: bundle for bundle in candidates}
        score_by_id = {value.memory_id: value.score for value in parsed.value}
        independently_sufficient = [
            bundle for bundle in candidates if score_by_id[bundle.memory_id] == 3
        ]
        selected: list[MemoryBundle] = []
        if independently_sufficient:
            candidate = independently_sufficient[0]
            if _fits(
                selected,
                candidate,
                max_items=max_selected_items,
                max_tokens=max_selected_tokens,
            ):
                selected.append(candidate)
        else:
            order = sorted(
                candidates,
                key=lambda bundle: (
                    -score_by_id[bundle.memory_id],
                    tuple(by_id).index(bundle.memory_id),
                ),
            )
            for candidate in order:
                if score_by_id[candidate.memory_id] <= 0:
                    continue
                if _fits(
                    selected,
                    candidate,
                    max_items=max_selected_items,
                    max_tokens=max_selected_tokens,
                ):
                    selected.append(candidate)
        return BatchPointwiseRun(
            tuple(selected),
            parsed.value,
            parsed.value and parsed.raw_attempts[-1] or "",
            parsed.raw_attempts,
            self.prompt_version,
        )


__all__ = [
    "ALLOWED_SCORES",
    "PROMPT_VERSION",
    "BatchPointwiseRun",
    "BatchPointwiseScorer",
    "PointwiseScore",
]
