from __future__ import annotations

import re
from dataclasses import asdict, dataclass, replace
from typing import Sequence

from experience_control.context.renderer import render_context
from experience_control.core.context import ContextState
from experience_control.core.models import MemoryBundle, OnlineTask, ReaderResult, TaskBrief
from experience_control.core.usage_rules import (
    RelationClaim,
    SetContributionReview as ContextualSetContributionReview,
)
from experience_control.feedback.review_parser import parse_contextual_set_review
from experience_control.prompts.contracts import PromptContract, build_prompt_contract
from experience_control.prompts.locale import markdown_repair_instruction
from experience_control.rendering.memory_card import render_memory_card
from experience_control.selection.common import (
    MarkdownParseError,
    call_markdown_with_parse_retries,
)


PROMPT_VERSION = "set-contribution-reviewer-v1"
CONTEXTUAL_PROMPT_VERSION = "contextual-set-contribution-reviewer-v2"
REVIEW_LABELS = {"有帮助", "无明显作用", "造成误导"}
CONFIDENCE_LABELS = {"高", "中", "低"}
RELATION_TYPES = {"combine_with", "prefer_over", "avoid_for"}
_HEADER = re.compile(r"^##\s*记忆\s+(\S+)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class ReviewFeatures:
    include_context_state: bool = True
    include_reader_trace: bool = True
    include_relation_attribution: bool = True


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

    def review_contextual(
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
    ) -> ContextualSetContributionReview:
        """Review every selected member and relation in one model call."""
        contract = self.render_contextual_contract(
            task,
            context,
            bundles,
            reader_result,
            result_correct=result_correct,
            relation_claims=relation_claims,
            max_proposed_rules=max_proposed_rules,
            features=features,
        )
        locale = context.language
        expected = tuple(bundle.memory_id for bundle in bundles)

        def parse_review(raw: str) -> ContextualSetContributionReview:
            value = parse_contextual_set_review(
                raw,
                locale=locale,
                expected_memory_ids=expected,
                task_id=task.task_id,
                max_proposed_rules=max_proposed_rules,
            )
            if (
                features is not None
                and not features.include_relation_attribution
                and value.relation_attributions
            ):
                raise MarkdownParseError(
                    "relation attributions are disabled for this ablation"
                )
            return value

        parsed = call_markdown_with_parse_retries(
            self.model,
            system_prompt=contract.system_prompt,
            user_prompt=contract.user_prompt,
            parser=parse_review,
            temperature=self.temperature,
            max_retries=self.max_parse_retries,
            retry_instruction=lambda error: markdown_repair_instruction(locale, error),
        )
        return replace(
            parsed.value,
            raw_markdown=parsed.raw_attempts[-1],
            raw_attempts=parsed.raw_attempts,
            prompt_version=CONTEXTUAL_PROMPT_VERSION,
        )

    @staticmethod
    def render_contextual_contract(
        task: OnlineTask,
        context: ContextState,
        bundles: Sequence[MemoryBundle],
        reader_result: ReaderResult,
        *,
        result_correct: bool,
        relation_claims: Sequence[RelationClaim] = (),
        max_proposed_rules: int = 3,
        features: ReviewFeatures | None = None,
    ) -> PromptContract:
        if task.task_id != context.task_id:
            raise ValueError("task and context IDs do not match")
        locale = context.language
        flags = features or ReviewFeatures()
        relations = "\n".join(
            f"- {', '.join(claim.participant_memory_ids)}: "
            f"{claim.relation_type} ({claim.confidence:.2f}) — {claim.rationale}"
            for claim in relation_claims
        ) or ("- 无" if locale == "zh-CN" else "- None")
        if not flags.include_relation_attribution:
            relations = (
                "- 本消融不提供且不要求关系归因"
                if locale == "zh-CN"
                else "- Relation attribution is withheld and not requested in this ablation"
            )
        output_format = _contextual_review_format(
            locale,
            max_proposed_rules,
            include_relations=flags.include_relation_attribution,
        )
        return build_prompt_contract(
            "reviewer",
            locale=locale,
            values={
                "question": task.question,
                "context": (
                    render_context(context)
                    if flags.include_context_state
                    else (
                        "本消融不提供任务—环境状态。"
                        if locale == "zh-CN"
                        else "Task-environment context is withheld in this ablation."
                    )
                ),
                "experiences": "\n\n".join(
                    render_memory_card(bundle, locale=locale) for bundle in bundles
                ),
                "relation_claims": relations,
                "reader_trace": (
                    _reader_trace(reader_result, locale)
                    if flags.include_reader_trace
                    else (
                        "本消融不提供 Reader 引用和依据。"
                        if locale == "zh-CN"
                        else "Reader citations and rationale are withheld in this ablation."
                    )
                ),
                "outcome": (
                    "正确" if result_correct and locale == "zh-CN" else
                    "错误" if locale == "zh-CN" else
                    "correct" if result_correct else "incorrect"
                ),
                "review_output_format": output_format,
            },
        )


def _reader_trace(result: ReaderResult, locale: str) -> str:
    if locale == "zh-CN":
        return (
            f"答案：{result.answer}\n"
            f"引用经验：{', '.join(result.cited_memory_ids) or '无'}\n"
            f"依据：{result.rationale}"
        )
    return (
        f"Answer: {result.answer}\n"
        f"Cited experiences: {', '.join(result.cited_memory_ids) or 'None'}\n"
        f"Rationale: {result.rationale}"
    )


def _contextual_review_format(
    locale: str, max_rules: int, *, include_relations: bool = True
) -> str:
    if locale == "zh-CN":
        relation_format = """仅对有依据的关系输出：

## 关系 M1, M2
类型：互补 | 冗余 | 替代 | 冲突
评估：可能得到支持 | 证据不足 | 可能不受支持
置信度：高 | 中 | 低
依据：一句可观察依据
适用环境：field operator value；无则写无
请求验证：删除 | 添加 | 替换 | 组合 | 无
""" if include_relations else "不要输出关系归因节。\n"
        return f"""# 固定输出格式

每条已选经验恰好输出一次：

## 成员 M-ID
判断：有帮助 | 无明显作用 | 造成误导
置信度：高 | 中 | 低
证据充分：是 | 否
依据：一句可观察依据
适用环境：field operator value；无则写无
不适用环境：field operator value；无则写无
使用说明：一句条件化说明

{relation_format}

最多输出 {max_rules} 条临时规则；没有则不输出规则节：

## 提议规则 R-ID
参与经验：M1:member, M2:member
动作：联合使用 | 优先使用 | 替代 | 避免使用 | 降低优先级
条件：field operator value；无则写无
任务范围：任务意图或领域；无则写无
置信度：0 到 1
状态：临时"""
    relation_format = """Output only supported relation attributions:

## Relation M1, M2
Type: complementary | redundant | replacement | conflicting
Assessment: likely supported | insufficient evidence | likely unsupported
Confidence: high | medium | low
Rationale: one observable reason
Applicable context: field operator value; write None when absent
Requested validation: deletion | addition | replacement | combination | none
""" if include_relations else "Do not output relation attribution sections.\n"
    return f"""# Fixed output format

Output every selected experience exactly once:

## Member M-ID
Label: helpful | no clear effect | misleading
Confidence: high | medium | low
Evidence sufficient: yes | no
Rationale: one observable reason
Applicable context: field operator value; write None when absent
Inapplicable context: field operator value; write None when absent
Usage guidance: one conditional instruction

{relation_format}

Output at most {max_rules} tentative rules; omit rule sections when there are none:

## Proposed rule R-ID
Participants: M1:member, M2:member
Action: combine | prefer | replace | avoid | downweight
Conditions: field operator value; write None when absent
Task scope: task intent or domain; write None when absent
Confidence: 0 to 1
Status: tentative"""


__all__ = [
    "CONTEXTUAL_PROMPT_VERSION",
    "PROMPT_VERSION",
    "ReviewFeatures",
    "SetContributionItem",
    "SetContributionRelation",
    "SetContributionReview",
    "SetContributionReviewer",
    "parse_set_contribution_review",
]
