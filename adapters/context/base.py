from __future__ import annotations

import re
from typing import Mapping, Protocol

from experience_control.core.context import ContextState, Scalar
from experience_control.core.models import OnlineTask


class ContextAdapter(Protocol):
    version: str

    def build(
        self,
        task: OnlineTask,
        *,
        agent_features: Mapping[str, Scalar],
    ) -> ContextState:
        ...


def detect_language(text: str, default: str = "en-US") -> str:
    chinese = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    if chinese > latin:
        return "zh-CN"
    return default


def task_intent(question: str) -> str:
    value = question.casefold()
    patterns = (
        ("temporal", r"\bwhen\b|\bbefore\b|\bafter\b|\bhow long\b|\bhow many days\b|\bdays ago\b|何时|什么时候|之前|之后|多久"),
        ("count", r"\bhow many\b|\bnumber of\b|多少|几(?:个|次|项)"),
        ("preference", r"\bprefer\b|\bfavou?rite\b|\blike most\b|偏好|最喜欢"),
        ("comparison", r"\bcompare\b|\bdifference\b|\bwhich .* more\b|比较|区别|哪个"),
        ("knowledge_update", r"\blatest\b|\bcurrent\b|\bnow\b|\bupdate\b|最新|当前|现在|更新"),
        ("future_plan", r"\bplan(?:ned)?\b|\bwill\b|\bgoing to\b|计划|将要|未来"),
    )
    for intent, pattern in patterns:
        if re.search(pattern, value):
            return intent
    return "factual_recall"


def target_entities(question: str, *, limit: int = 8) -> tuple[str, ...]:
    quoted = re.findall(r"[\"“](.*?)[\"”]", question)
    capitalized = re.findall(
        r"\b(?:[A-Z][A-Za-z0-9'_-]*)(?:\s+[A-Z][A-Za-z0-9'_-]*)*\b",
        question,
    )
    chinese = re.findall(r"[\u4e00-\u9fff]{2,8}", question)
    values = []
    for value in (*quoted, *capitalized, *chinese):
        normalized = value.strip()
        if normalized and normalized not in values:
            values.append(normalized)
    return tuple(values[:limit])


def visible_roles(task: OnlineTask) -> str:
    roles = sorted(
        {
            str(turn.get("role", ""))
            for session in task.sessions
            for turn in session.get("turns", ())
            if turn.get("role")
        }
    )
    return ",".join(roles)


__all__ = [
    "ContextAdapter",
    "detect_language",
    "target_entities",
    "task_intent",
    "visible_roles",
]
