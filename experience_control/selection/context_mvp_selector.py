from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from experience_control.context.renderer import render_context
from experience_control.core.context import ContextState
from experience_control.core.models import CandidatePool, MemoryBundle, OnlineTask
from experience_control.core.usage_rules import SetSelectionResult
from experience_control.rendering.memory_card import render_memory_card
from experience_control.selection.common import (
    MarkdownParseError,
    call_markdown_with_parse_retries,
)
from experience_control.selection.token_counter import fixed_token_count


PROMPT_VERSION = "longmemeval-context-minimal-set-selector-v2"

_SYSTEM_PROMPTS = {
    "en-US": """You are an experience-set selector. Select experiences only; do not answer the task and do not access gold answers, official evidence labels, official question types, or evaluation results.

Task–environment context:
Structured conditions visible before selection that may affect whether a historical experience applies, such as time, entity state, whether an event has already occurred or is only planned, and the scope of the current question.

Experience set:
The subset of candidate experiences actually provided to the task executor. It may be empty, contain one experience, or contain multiple experiences.

Set selection:
Directly choose the smallest subset of candidate experiences expected to be sufficient for the current task under the fixed item and token budgets. Do not add a second experience when one is sufficient, and select an empty set when no candidate is appropriate.

Minimality requirements:
1. Task–environment context describes constraints; it is not evidence.
2. Every selected experience must contribute a distinct fact or constraint that is necessary for answering the task.
3. If removing one selected experience would leave all required information covered, omit that experience.

Sufficiency:
The selected set covers the facts, time constraints, entity constraints, and state conditions needed to answer the task, without unresolved critical information.

Use only the current dynamic input and follow the fixed Markdown output format exactly.""",
    "zh-CN": """你是经验集合选择器。你只选择经验，不回答当前任务，也不得接触标准答案、官方证据、官方题型或评价结果。

任务—环境信息：
选择前可见、可能影响历史经验是否适用的结构化条件，例如时间、实体状态、事件已经发生还是仅为计划，以及当前问题的范围。

经验集合：
实际交给任务执行模型的候选经验子集，可以为空、包含一条或包含多条。

集合选择：
在固定经验条数和 token 预算下，直接选择预计足以支持当前任务的最小候选子集。一条经验足够时不要增加第二条，没有合适经验时选择空集。

最小性要求：
1. 任务—环境信息只描述约束，不是回答证据。
2. 每条入选经验都必须提供回答所必需且其他入选经验没有提供的事实或约束。
3. 删除某条经验后若所需信息仍然完整，则必须省略该经验。

充分性：
所选集合覆盖任务所需的事实、时间约束、实体约束和状态条件，不存在尚未解决的关键信息。

只使用当前动态输入，并严格遵循固定 Markdown 输出格式。""",
}

_HEADINGS = {
    "en-US": {
        "selected": "Selected Experience Set",
        "sufficiency": "Set Sufficiency",
        "confidence": "Selection Confidence",
        "missing": "Missing Information",
        "contributions": "Unique Contribution of Each Selected Experience",
        "rationale": "Selection Rationale",
    },
    "zh-CN": {
        "selected": "最终经验集合",
        "sufficiency": "集合充分性",
        "confidence": "选择置信度",
        "missing": "缺失信息",
        "contributions": "每条入选经验的独有贡献",
        "rationale": "选择依据",
    },
}


@dataclass(frozen=True)
class ContextMvpPrompt:
    system_prompt: str
    user_prompt: str
    locale: Literal["zh-CN", "en-US"]
    version: str = PROMPT_VERSION


@dataclass(frozen=True)
class ContextMvpSelectionRun:
    result: SetSelectionResult
    selected_bundles: tuple[MemoryBundle, ...]
    raw_attempts: tuple[str, ...]
    prompt: ContextMvpPrompt

    @property
    def model_call_count(self) -> int:
        return len(self.raw_attempts)

    def to_dict(self) -> dict[str, object]:
        return {
            "selected_memory_ids": list(self.result.selected_memory_ids),
            "sufficiency": self.result.sufficiency,
            "confidence": self.result.confidence,
            "missing_information": list(self.result.missing_information),
            "unique_contributions": [
                {"memory_id": memory_id, "contribution": contribution}
                for memory_id, contribution in self.result.unique_contributions
            ],
            "selection_rationale": self.result.verification_reason,
            "relation_claims": [],
            "matched_rule_ids": [],
            "raw_markdown": self.result.raw_markdown,
            "raw_attempts": list(self.raw_attempts),
            "model_call_count": self.model_call_count,
            "prompt_version": self.prompt.version,
            "locale": self.prompt.locale,
        }


def _sections(markdown: str) -> dict[str, str]:
    headers = list(re.finditer(r"^##\s+(.+?)\s*$", markdown, re.MULTILINE))
    values: dict[str, str] = {}
    for index, header in enumerate(headers):
        end = headers[index + 1].start() if index + 1 < len(headers) else len(markdown)
        name = header.group(1).strip()
        if name in values:
            raise MarkdownParseError(f"duplicate Markdown section: {name}")
        values[name] = markdown[header.end() : end].strip()
    return values


def _required(sections: dict[str, str], heading: str) -> str:
    if heading not in sections:
        raise MarkdownParseError(f"missing Markdown section: {heading}")
    value = sections[heading].strip()
    if not value:
        raise MarkdownParseError(f"empty Markdown section: {heading}")
    return value


def _bullets(value: str) -> tuple[str, ...]:
    if value.strip().casefold() in {"none", "无"}:
        return ()
    items = tuple(
        match.group(1).strip()
        for match in re.finditer(r"^-\s*(.+?)\s*$", value, re.MULTILINE)
        if match.group(1).strip().casefold() not in {"none", "无"}
    )
    if not items and value.strip() not in {"- None", "- 无"}:
        raise MarkdownParseError("section must use Markdown bullet lines or None")
    return items


def _unique_contributions(
    value: str, selected: tuple[str, ...]
) -> tuple[tuple[str, str], ...]:
    if not selected:
        if value.strip().casefold() not in {"none", "- none", "无", "- 无"}:
            raise MarkdownParseError("empty selections must report no unique contributions")
        return ()
    parsed: list[tuple[str, str]] = []
    for match in re.finditer(r"^-\s*([^:\s]+)\s*:\s*(.+?)\s*$", value, re.MULTILINE):
        memory_id, contribution = match.group(1).strip(), match.group(2).strip()
        if not contribution or contribution.casefold() in {"none", "无"}:
            raise MarkdownParseError("each selected experience needs a unique contribution")
        parsed.append((memory_id, contribution))
    actual = tuple(memory_id for memory_id, _ in parsed)
    if len(set(actual)) != len(actual) or set(actual) != set(selected):
        raise MarkdownParseError(
            "unique contributions must cover each selected experience exactly once"
        )
    return tuple(parsed)


def parse_context_mvp_selection(
    markdown: str,
    *,
    locale: Literal["zh-CN", "en-US"],
    candidates: tuple[MemoryBundle, ...],
    max_selected_memories: int,
    max_selected_tokens: int,
) -> SetSelectionResult:
    headings = _HEADINGS[locale]
    sections = _sections(markdown)
    if set(sections) != set(headings.values()):
        unexpected = sorted(set(sections).difference(headings.values()))
        missing = sorted(set(headings.values()).difference(sections))
        raise MarkdownParseError(
            f"output sections differ from the fixed protocol; missing={missing}, unexpected={unexpected}"
        )
    selected = _bullets(_required(sections, headings["selected"]))
    allowed = {candidate.memory_id for candidate in candidates}
    if len(set(selected)) != len(selected) or any(value not in allowed for value in selected):
        raise MarkdownParseError("selected set contains duplicate or unknown memory IDs")
    if len(selected) > max_selected_memories:
        raise MarkdownParseError("selected set exceeds the experience-count budget")
    by_id = {candidate.memory_id: candidate for candidate in candidates}
    selected_tokens = sum(
        fixed_token_count(
            render_memory_card(
                by_id[memory_id],
                locale=locale,
                include_usage_metadata=False,
            )
        )
        for memory_id in selected
    )
    if selected_tokens > max_selected_tokens:
        raise MarkdownParseError("selected set exceeds the context-token budget")

    sufficiency_labels = {
        "en-US": {
            "sufficient": "sufficient",
            "insufficient": "insufficient",
            "uncertain": "uncertain",
        },
        "zh-CN": {"充分": "sufficient", "不充分": "insufficient", "不确定": "uncertain"},
    }[locale]
    sufficiency = sufficiency_labels.get(
        _required(sections, headings["sufficiency"]).strip()
    )
    if sufficiency is None:
        raise MarkdownParseError("invalid set sufficiency label")
    try:
        confidence = float(_required(sections, headings["confidence"]))
    except ValueError as error:
        raise MarkdownParseError("selection confidence is not numeric") from error
    if not 0 <= confidence <= 1:
        raise MarkdownParseError("selection confidence must be between 0 and 1")
    rationale = _required(sections, headings["rationale"])
    contributions = _unique_contributions(
        _required(sections, headings["contributions"]), selected
    )
    return SetSelectionResult(
        selected_memory_ids=selected,
        sufficiency=sufficiency,
        confidence=confidence,
        relation_claims=(),
        matched_rule_ids=(),
        missing_information=_bullets(_required(sections, headings["missing"])),
        recommend_verification=False,
        verification_reason=rationale,
        raw_markdown=markdown,
        unique_contributions=contributions,
    )


def render_context_mvp_prompt(
    task: OnlineTask,
    pool: CandidatePool,
    *,
    context: ContextState | None,
    locale: Literal["zh-CN", "en-US"],
    max_selected_memories: int,
    max_selected_tokens: int,
) -> ContextMvpPrompt:
    candidates = "\n\n".join(
        render_memory_card(
            bundle,
            locale=locale,
            include_usage_metadata=False,
        )
        for bundle in pool.candidates
    )
    if locale == "en-US":
        context_section = (
            f"\n\n# Task–environment context\n\n{render_context(context).strip()}"
            if context is not None
            else ""
        )
        user = f"""# Task

{task.question}{context_section}

# Candidate experiences

{candidates}

# Fixed budgets

- Maximum selected experiences: {max_selected_memories}
- Maximum selected experience context: {max_selected_tokens} tokens

# Fixed output format

## Selected Experience Set
- M-ID
- None

## Set Sufficiency
sufficient | insufficient | uncertain

## Selection Confidence
0.82

## Missing Information
- one missing item
- None

## Unique Contribution of Each Selected Experience
- M-ID: one fact or constraint supplied only by this selected experience
- None

## Selection Rationale
One brief explanation of why the selected experiences are sufficient or insufficient.
"""
    else:
        context_section = (
            f"\n\n# 任务—环境信息\n\n{render_context(context).strip()}"
            if context is not None
            else ""
        )
        user = f"""# 当前任务

{task.question}{context_section}

# 候选经验

{candidates}

# 固定预算

- 最大经验条数：{max_selected_memories}
- 最大经验上下文：{max_selected_tokens} tokens

# 固定输出格式

## 最终经验集合
- M-ID
- 无

## 集合充分性
充分 | 不充分 | 不确定

## 选择置信度
0.82

## 缺失信息
- 一项缺失内容
- 无

## 每条入选经验的独有贡献
- M-ID：仅由该条入选经验提供的一项必要事实或约束
- 无

## 选择依据
简要说明所选经验为什么足以或不足以支持任务。
"""
    return ContextMvpPrompt(_SYSTEM_PROMPTS[locale], user, locale)


class ContextMvpSetSelector:
    def __init__(self, model, *, temperature: float = 0.1, max_parse_retries: int = 2):
        self.model = model
        self.temperature = temperature
        self.max_parse_retries = max_parse_retries

    def select(
        self,
        task: OnlineTask,
        pool: CandidatePool,
        *,
        context: ContextState | None,
        locale: Literal["zh-CN", "en-US"] = "en-US",
        max_selected_memories: int = 4,
        max_selected_tokens: int = 2048,
    ) -> ContextMvpSelectionRun:
        prompt = render_context_mvp_prompt(
            task,
            pool,
            context=context,
            locale=locale,
            max_selected_memories=max_selected_memories,
            max_selected_tokens=max_selected_tokens,
        )
        candidates = tuple(pool.candidates)
        parsed = call_markdown_with_parse_retries(
            self.model,
            system_prompt=prompt.system_prompt,
            user_prompt=prompt.user_prompt,
            parser=lambda markdown: parse_context_mvp_selection(
                markdown,
                locale=locale,
                candidates=candidates,
                max_selected_memories=max_selected_memories,
                max_selected_tokens=max_selected_tokens,
            ),
            temperature=self.temperature,
            max_retries=self.max_parse_retries,
            retry_instruction=lambda error: (
                "The previous response could not be parsed: "
                f"{error}\nReturn only the six required Markdown sections."
                if locale == "en-US"
                else f"上一条输出无法解析：{error}\n请只返回六个固定 Markdown 章节。"
            ),
        )
        by_id = {bundle.memory_id: bundle for bundle in candidates}
        selected = tuple(
            by_id[memory_id] for memory_id in parsed.value.selected_memory_ids
        )
        return ContextMvpSelectionRun(parsed.value, selected, parsed.raw_attempts, prompt)


__all__ = [
    "PROMPT_VERSION",
    "ContextMvpPrompt",
    "ContextMvpSelectionRun",
    "ContextMvpSetSelector",
    "parse_context_mvp_selection",
    "render_context_mvp_prompt",
]
