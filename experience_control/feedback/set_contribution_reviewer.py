from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Sequence

from experience_control.core.models import MemoryBundle, ReaderResult, TaskBrief
from experience_control.rendering.memory_card import render_memory_card
from experience_control.selection.common import (
    MarkdownParseError,
    call_markdown_with_parse_retries,
)


PROMPT_VERSION = "set-contribution-reviewer-v1"
REVIEW_LABELS = {"有帮助", "无明显作用", "造成误导"}
CONFIDENCE_LABELS = {"高", "中", "低"}
RELATION_TYPES = {"combine_with", "prefer_over", "avoid_for"}
_HEADER = re.compile(r"^##\s*记忆\s+(\S+)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class SetContributionItem:
    memory_id: str
    label: str
    confidence: str
    evidence_sufficient: bool
    evidence: str
    usage_guidance: str


@dataclass(frozen=True)
class SetContributionRelation:
    source_memory_id: str
    relation_type: str
    target: str
    note: str


@dataclass(frozen=True)
class SetContributionReview:
    items: tuple[SetContributionItem, ...]
    relations: tuple[SetContributionRelation, ...]
    raw_markdown: str
    raw_attempts: tuple[str, ...]
    prompt_version: str = PROMPT_VERSION

    @property
    def model_call_count(self) -> int:
        return len(self.raw_attempts)

    def to_dict(self) -> dict:
        return {
            "items": [asdict(item) for item in self.items],
            "relations": [asdict(relation) for relation in self.relations],
            "raw_markdown": self.raw_markdown,
            "raw_attempts": list(self.raw_attempts),
            "model_call_count": self.model_call_count,
            "prompt_version": self.prompt_version,
        }


def _field(block: str, name: str) -> str:
    match = re.search(
        rf"^{re.escape(name)}\s*[：:]\s*(.+?)\s*$", block, re.MULTILINE
    )
    return "" if match is None else match.group(1).strip()


def parse_set_contribution_review(
    markdown: str, expected_memory_ids: Sequence[str]
) -> tuple[tuple[SetContributionItem, ...], tuple[SetContributionRelation, ...]]:
    relation_header = re.search(r"^##\s*关系更新\s*$", markdown, re.MULTILINE)
    item_text = markdown if relation_header is None else markdown[: relation_header.start()]
    headers = list(_HEADER.finditer(item_text))
    items = []
    for index, header in enumerate(headers):
        end = headers[index + 1].start() if index + 1 < len(headers) else len(item_text)
        block = item_text[header.end() : end]
        label = _field(block, "判断")
        confidence = _field(block, "置信度")
        evidence_sufficient = _field(block, "证据充分")
        evidence = _field(block, "依据")
        guidance = _field(block, "后续使用")
        if (
            label not in REVIEW_LABELS
            or confidence not in CONFIDENCE_LABELS
            or evidence_sufficient not in {"是", "否"}
            or not evidence
            or not guidance
        ):
            raise MarkdownParseError(f"无法解析经验复盘：{header.group(1)}")
        items.append(
            SetContributionItem(
                header.group(1),
                label,
                confidence,
                evidence_sufficient == "是",
                evidence,
                guidance,
            )
        )
    expected = tuple(expected_memory_ids)
    actual = tuple(item.memory_id for item in items)
    if len(set(actual)) != len(actual) or set(actual) != set(expected):
        raise MarkdownParseError(
            f"集合复盘必须覆盖每条已选经验恰好一次：{actual} != {expected}"
        )

    relations = []
    allowed = set(expected)
    relation_text = "" if relation_header is None else markdown[relation_header.end() :]
    for line in relation_text.splitlines():
        if not line.strip() or line.strip() in {"无", "- 无"}:
            continue
        pair = re.match(
            r"^-\s*(\S+)\s+与\s+(\S+)\s*[：:]\s*"
            r"(combine_with|prefer_over|avoid_for)(?:\s*[—-]\s*(.+))?\s*$",
            line,
        )
        unary = re.match(
            r"^-\s*(\S+)\s*[：:]\s*(combine_with|prefer_over|avoid_for)"
            r"(?:\s*[—-]\s*(.+))?\s*$",
            line,
        )
        if pair:
            source, target, relation_type, note = pair.groups()
        elif unary:
            source, relation_type, note = unary.groups()
            target = "task_scope"
        else:
            raise MarkdownParseError(f"无法解析关系更新：{line}")
        if source not in allowed or (
            target != "task_scope" and target not in allowed
        ):
            raise MarkdownParseError("关系更新包含未选经验 ID")
        relations.append(
            SetContributionRelation(
                source,
                relation_type,
                target,
                (note or "未提供").strip(),
            )
        )
    return tuple(items), tuple(relations)


class SetContributionReviewer:
    def __init__(
        self, model, *, temperature: float = 0.1, max_parse_retries: int = 2
    ):
        self.model = model
        self.temperature = temperature
        self.max_parse_retries = max_parse_retries

    def review(
        self,
        task: TaskBrief,
        bundles: Sequence[MemoryBundle],
        reader_result: ReaderResult,
        *,
        result_correct: bool,
    ) -> SetContributionReview:
        cards = "\n\n".join(render_memory_card(bundle) for bundle in bundles)
        prompt = f"""# 当前问题

{task.raw_question}

# 最终经验集

{cards}

# Reader 结果

答案：{reader_result.answer}
引用经验：{', '.join(reader_result.cited_memory_ids) or '无'}
依据：{reader_result.rationale}
任务结果：{'正确' if result_correct else '错误'}

# 复盘要求

一次性覆盖全部已选经验。分别判断有帮助、无明显作用或造成误导，
给出置信度、证据充分性和后续使用说明，并仅声明有依据的关系更新。
不得提出新答案，不得为每条经验另行调用模型。

# 输出格式

## 记忆 M-ID
判断：有帮助
置信度：高
证据充分：是
依据：一句具体依据
后续使用：一句适用或排除说明

## 关系更新
- M1 与 M2：combine_with — 一句说明
"""
        expected = tuple(bundle.memory_id for bundle in bundles)
        parsed = call_markdown_with_parse_retries(
            self.model,
            system_prompt=(
                "你是任务结束后的集合贡献复盘器。一次调用同时复盘整个经验集，"
                "不参与在线选择。"
            ),
            user_prompt=prompt,
            parser=lambda raw: parse_set_contribution_review(raw, expected),
            temperature=self.temperature,
            max_retries=self.max_parse_retries,
        )
        items, relations = parsed.value
        return SetContributionReview(
            items,
            relations,
            parsed.raw_attempts[-1],
            parsed.raw_attempts,
        )


__all__ = [
    "PROMPT_VERSION",
    "SetContributionItem",
    "SetContributionRelation",
    "SetContributionReview",
    "SetContributionReviewer",
    "parse_set_contribution_review",
]
