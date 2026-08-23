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


PROMPT_VERSION = "minimum-sufficient-set-selector-v1"
RELATION_TYPES = {"互补", "冗余", "替代", "冲突", "状态不匹配"}


@dataclass(frozen=True)
class SetRelationClaim:
    left_memory_id: str
    right_memory_id: str | None
    relation_type: str
    reason: str


@dataclass(frozen=True)
class SetSelectionRun:
    selected_bundles: tuple[MemoryBundle, ...]
    sufficiency: str
    confidence: float
    reason: str
    relations: tuple[SetRelationClaim, ...]
    missing_information: str
    model_requested_verification: bool
    verification_reasons: tuple[str, ...]
    raw_markdown: str
    raw_attempts: tuple[str, ...]
    prompt_version: str = PROMPT_VERSION

    @property
    def model_call_count(self) -> int:
        return len(self.raw_attempts)

    @property
    def requires_verification(self) -> bool:
        return bool(self.verification_reasons)

    @property
    def selected_token_count(self) -> int:
        return sum(
            fixed_token_count(render_memory_card(bundle))
            for bundle in self.selected_bundles
        )

    def to_dict(self) -> dict:
        return {
            "mode": "minimum_sufficient_set",
            "selected_memory_ids": [
                bundle.memory_id for bundle in self.selected_bundles
            ],
            "sufficiency": self.sufficiency,
            "confidence": self.confidence,
            "reason": self.reason,
            "relations": [asdict(relation) for relation in self.relations],
            "missing_information": self.missing_information,
            "model_requested_verification": self.model_requested_verification,
            "verification_reasons": list(self.verification_reasons),
            "requires_verification": self.requires_verification,
            "raw_markdown": self.raw_markdown,
            "raw_attempts": list(self.raw_attempts),
            "model_call_count": self.model_call_count,
            "selected_token_count": self.selected_token_count,
            "prompt_version": self.prompt_version,
        }


@dataclass(frozen=True)
class ParsedSetSelection:
    selected_ids: tuple[str, ...]
    sufficiency: str
    confidence: float
    reason: str
    relations: tuple[SetRelationClaim, ...]
    missing_information: str
    requested_verification: bool


def _section(markdown: str, start: str, end: str) -> tuple[str, str]:
    match = re.search(
        rf"^{re.escape(start)}[ \t]*[：:][ \t]*(.*?)\n"
        rf"(.*?)(?=^{re.escape(end)}[ \t]*[：:])",
        markdown,
        re.MULTILINE | re.DOTALL,
    )
    if not match:
        raise MarkdownParseError(f"缺少 {start} 区块")
    return match.group(1).strip(), match.group(2).strip()


def parse_set_selection(
    markdown: str,
    *,
    candidates: Sequence[MemoryBundle],
    max_selected_items: int,
    max_selected_tokens: int,
) -> ParsedSetSelection:
    if re.search(r"^(?:#{1,6}\s*)?答案\s*[：:]", markdown, re.MULTILINE):
        raise MarkdownParseError("集合选择器不得输出答案字段")
    allowed = {bundle.memory_id for bundle in candidates}
    selected_inline, selected_block = _section(markdown, "最终选择", "选择依据")
    selected_values = selected_block if selected_block else selected_inline
    if selected_values in {"", "无", "- 无"}:
        selected_ids: tuple[str, ...] = ()
    else:
        selected_ids = tuple(
            match.group(1).strip()
            for match in re.finditer(r"^-\s*(\S+)\s*$", selected_values, re.MULTILINE)
        )
    if len(set(selected_ids)) != len(selected_ids) or any(
        memory_id not in allowed for memory_id in selected_ids
    ):
        raise MarkdownParseError("最终选择包含重复或未知经验 ID")
    if len(selected_ids) > max_selected_items:
        raise MarkdownParseError("最终选择超过经验条数预算")
    by_id = {bundle.memory_id: bundle for bundle in candidates}
    selected_bundles = tuple(by_id[memory_id] for memory_id in selected_ids)
    token_count = sum(
        fixed_token_count(render_memory_card(bundle)) for bundle in selected_bundles
    )
    if token_count > max_selected_tokens:
        raise MarkdownParseError("最终选择超过经验 token 预算")

    reason = re.search(r"^选择依据\s*[：:]\s*(.+?)\s*$", markdown, re.MULTILINE)
    sufficiency = re.search(r"^充分性\s*[：:]\s*(充分|不充分)\s*$", markdown, re.MULTILINE)
    confidence = re.search(r"^置信度\s*[：:]\s*(0(?:\.\d+)?|1(?:\.0+)?)\s*$", markdown, re.MULTILINE)
    missing = re.search(r"^仍缺信息\s*[：:]\s*(.+?)\s*$", markdown, re.MULTILINE)
    verify = re.search(r"^是否需要复核\s*[：:]\s*(是|否)\s*$", markdown, re.MULTILINE)
    if not all((reason, sufficiency, confidence, missing, verify)):
        raise MarkdownParseError("集合选择输出缺少选择依据、充分性、置信度、仍缺信息或复核字段")

    relation_match = re.search(
        r"^关系[ \t]*[：:][ \t]*(.*?)\n(.*?)(?=^仍缺信息[ \t]*[：:])",
        markdown,
        re.MULTILINE | re.DOTALL,
    )
    if not relation_match:
        raise MarkdownParseError("缺少关系区块")
    relation_text = "\n".join(
        value for value in relation_match.groups() if value.strip()
    ).strip()
    relations = []
    if relation_text not in {"", "无", "- 无"}:
        for line in relation_text.splitlines():
            pair = re.match(
                r"^-\s*(\S+)\s+与\s+(\S+)\s*[：:]\s*"
                r"(互补|冗余|替代|冲突|状态不匹配)(?:\s*[—-]\s*(.+))?\s*$",
                line,
            )
            unary = re.match(
                r"^-\s*(\S+)\s*[：:]\s*"
                r"(互补|冗余|替代|冲突|状态不匹配)(?:\s*[—-]\s*(.+))?\s*$",
                line,
            )
            if pair:
                left, right, relation_type, relation_reason = pair.groups()
            elif unary:
                left, relation_type, relation_reason = unary.groups()
                right = None
            else:
                raise MarkdownParseError(f"无法解析关系行：{line}")
            if left not in allowed or (right is not None and right not in allowed):
                raise MarkdownParseError("关系声明包含未知经验 ID")
            relations.append(
                SetRelationClaim(
                    left,
                    right,
                    relation_type,
                    (relation_reason or "未提供").strip(),
                )
            )
    return ParsedSetSelection(
        selected_ids,
        sufficiency.group(1),
        float(confidence.group(1)),
        reason.group(1).strip(),
        tuple(relations),
        missing.group(1).strip(),
        verify.group(1) == "是",
    )


class SetSelector:
    def __init__(
        self,
        model,
        *,
        temperature: float = 0.1,
        max_parse_retries: int = 2,
        confidence_threshold: float = 0.7,
    ):
        if not 0 <= confidence_threshold <= 1:
            raise ValueError("confidence_threshold must be between 0 and 1")
        self.model = model
        self.temperature = temperature
        self.max_parse_retries = max_parse_retries
        self.confidence_threshold = confidence_threshold

    def select(
        self,
        task: TaskBrief,
        pool: CandidatePool,
        *,
        max_selected_items: int,
        max_selected_tokens: int,
    ) -> SetSelectionRun:
        candidates = tuple(pool.candidates)
        cards = "\n\n".join(render_memory_card(bundle) for bundle in candidates)
        prompt = f"""# 当前问题

{task.raw_question}

# 问题时间

{task.temporal_anchor or '未提供'}

# 候选经验集合

{cards}

# 固定预算

- 最多经验条数：{max_selected_items}
- 最大经验 token：{max_selected_tokens}

# 选择要求

一次性选择规模最小且信息充分的经验子集。允许空集、单条或多条经验。
同时识别最影响选择的互补、冗余、替代、冲突或状态不匹配关系。
不得回答当前问题，不得推测标准答案。

# 输出格式

最终选择：
- M-ID
选择依据：一句具体理由
充分性：充分或不充分
置信度：0.82
关系：
- M1 与 M2：互补 — 一句说明
仍缺信息：无
是否需要复核：是或否
"""
        parsed = call_markdown_with_parse_retries(
            self.model,
            system_prompt=(
                "你是最小充分经验集 Selector。一次读取全部候选并直接做集合级子集决策，"
                "不得逐候选调用或回答问题。"
            ),
            user_prompt=prompt,
            parser=lambda raw: parse_set_selection(
                raw,
                candidates=candidates,
                max_selected_items=max_selected_items,
                max_selected_tokens=max_selected_tokens,
            ),
            temperature=self.temperature,
            max_retries=self.max_parse_retries,
        )
        value = parsed.value
        by_id = {bundle.memory_id: bundle for bundle in candidates}
        selected = tuple(by_id[memory_id] for memory_id in value.selected_ids)
        reasons = []
        if len(selected) >= 2:
            reasons.append("selected_multiple")
        if any(
            relation.relation_type in {"互补", "冗余", "替代", "冲突"}
            for relation in value.relations
        ):
            reasons.append("relation_declared")
        if value.confidence < self.confidence_threshold:
            reasons.append("low_confidence")
        if value.sufficiency != "充分" or value.missing_information != "无":
            reasons.append("insufficient")
        return SetSelectionRun(
            selected,
            value.sufficiency,
            value.confidence,
            value.reason,
            value.relations,
            value.missing_information,
            value.requested_verification,
            tuple(dict.fromkeys(reasons)),
            parsed.raw_attempts[-1],
            parsed.raw_attempts,
        )


__all__ = [
    "PROMPT_VERSION",
    "RELATION_TYPES",
    "ParsedSetSelection",
    "SetRelationClaim",
    "SetSelectionRun",
    "SetSelector",
    "parse_set_selection",
]
