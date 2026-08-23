from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from experience_control.prompts.concepts import (
    CONCEPT_CONTRACT_VERSION,
    render_concepts,
)
from experience_control.prompts.locale import normalize_locale


TEMPLATE_ROOT = Path(__file__).resolve().parent / "templates"
PROMPT_CONTRACT_VERSION = "contextual-markdown-contract-v2"

ROLE_BOUNDARIES = {
    "selector": {
        "zh-CN": "你是任务—环境条件化集合选择器。你只选择经验集合，不回答当前问题，不接触标准答案、官方证据或评价结果。",
        "en-US": "You are the task–environment contextual set selector. Select an experience set only; do not answer the task or access gold answers, official evidence labels, or evaluation results.",
    },
    "verifier": {
        "zh-CN": "你是集合充分性验证器。你至多一次复核拟选集合，不逐候选或逐候选对调用，也不回答当前问题。",
        "en-US": "You are the set-sufficiency verifier. Revise the proposed set in at most one call; do not make per-candidate or per-pair calls and do not answer the task.",
    },
    "relation_blind": {
        "zh-CN": "你是关系盲批量评分器。一次覆盖全部候选，但独立评分每条经验；禁止分析候选间关系或回答当前问题。",
        "en-US": "You are the relation-blind batch scorer. Cover all candidates in one call but score each independently; do not analyze relations or answer the task.",
    },
    "reader": {
        "zh-CN": "你是固定任务执行模型。只能使用当前问题、必要环境约束和最终经验集合；不得看到未选候选、检索分数、选择理由、规则置信度或评价结果。",
        "en-US": "You are the fixed task executor. Use only the question, necessary context constraints, and final experience set; do not access unselected candidates, retrieval scores, selection rationale, rule confidence, or evaluation results.",
    },
    "reviewer": {
        "zh-CN": "你是任务完成后的集合贡献复盘器。一次复盘整个经验集合，只能提出临时规则，不得把规则标为已验证，也不得复制完整问答对。",
        "en-US": "You are the post-task set contribution reviewer. Review the whole set in one call, propose tentative rules only, never mark a rule validated, and do not copy a complete question-answer pair.",
    },
}


@dataclass(frozen=True)
class PromptContract:
    role: str
    locale: str
    system_prompt: str
    user_prompt: str
    concept_contract_version: str = CONCEPT_CONTRACT_VERSION
    prompt_contract_version: str = PROMPT_CONTRACT_VERSION

    @property
    def version(self) -> str:
        return (
            f"{self.prompt_contract_version}:{self.concept_contract_version}:"
            f"{self.role}:{self.locale}"
        )


def build_prompt_contract(
    role: str,
    *,
    locale: str,
    values: Mapping[str, object],
) -> PromptContract:
    normalized = normalize_locale(locale)
    if role not in ROLE_BOUNDARIES:
        raise ValueError(f"unsupported prompt role: {role}")
    template_path = TEMPLATE_ROOT / normalized / f"{role}.md"
    template = template_path.read_text(encoding="utf-8")
    system = (
        ROLE_BOUNDARIES[role][normalized]
        + "\n\n# Concept contract\n\n"
        + render_concepts(normalized)
        + "\n\n# Judgment principles\n\n"
        + (
            "只依据当前动态输入；历史规则只有在当前条件匹配时才可用。临时规则只是未经重放支持的弱提示，不得改变排序或扩展候选；已验证规则才可用于有界排序。avoid 规则只能警示和降权，不能删除事实经验。输出必须严格符合固定 Markdown 格式。"
            if normalized == "zh-CN"
            else "Use only the current dynamic input; apply a historical rule only when its conditions match. A tentative rule is an unvalidated weak hint and must not change ranking or expand candidates; only a validated rule may affect bounded ranking. An avoid rule may warn or downweight but never delete factual experience. Follow the fixed Markdown output format exactly."
        )
    )
    user = template.format_map({key: str(value) for key, value in values.items()})
    return PromptContract(role, normalized, system, user)


__all__ = [
    "PROMPT_CONTRACT_VERSION",
    "PromptContract",
    "build_prompt_contract",
]
