from __future__ import annotations

import re
from typing import Mapping

from adapters.context.base import task_intent
from experience_control.core.context import ContextState, Scalar
from experience_control.core.models import OnlineTask


class LongMemEvalContextAdapter:
    version = "longmemeval-context-v2"

    @staticmethod
    def _intent(question: str) -> str:
        value = question.casefold()
        if re.search(r"\border\b|\bearliest\b|\blatest\b|\bwhich .* first\b", value):
            return "Order or compare events by time."
        if re.search(r"\bwhen\b|\bwhat time\b", value):
            return "Locate the requested event or state in time."
        if re.search(
            r"\bhow long\b|\bhow .* (?:older|earlier|faster)\b|\bhow many days\b|\btotal (?:cost|amount)\b",
            value,
        ):
            return "Compute the requested quantity from applicable historical facts."
        if re.search(r"\bhow many\b|\btotal number\b|\bnumber of\b", value):
            return "Count distinct matching items or events."
        if re.search(r"\bcurrent\b|\bprevious\b|\bbefore I (?:got|updated|started)\b", value):
            return "Resolve the requested state at the specified point in time."
        if re.search(r"\bupcoming\b|\bplanning\b|\bnext week\b|\bsuggest", value):
            return "Recommend an option for the stated future plan."
        if re.search(r"\bfavou?rite\b|\bprefer\b", value):
            return "Retrieve the user's stated preference."
        return "Recall the requested historical fact."

    @staticmethod
    def _entities(question: str) -> tuple[str, ...]:
        values: list[str] = []
        for value in re.findall(r"['\"]([^'\"]{2,80})['\"]", question):
            if value not in values:
                values.append(value)
        ignored = {"what", "which", "when", "where", "how", "can", "do", "i", "i've", "i'm"}
        for value in re.findall(
            r"\b(?:[A-Z][A-Za-z0-9'_-]*)(?:\s+[A-Z][A-Za-z0-9'_-]*)*\b",
            question,
        ):
            if value.casefold() not in ignored and value not in values:
                values.append(value)
        possessive = re.search(
            r"\bmy\s+(.+?)(?=\s+(?:from|with|before|after|compared|during|in|at|on|to|every|is|was|did|do|have|has|were)\b|[?.!,]|$)",
            question,
            re.IGNORECASE,
        )
        if possessive:
            value = possessive.group(1).strip()
            if value.casefold() not in {"favorite", "current", "previous"} and value not in values:
                values.append(value)
        return tuple(values[:6])

    @staticmethod
    def _time_scope(question: str, anchor: str | None) -> str:
        match = re.search(
            r"\b(last weekend|last few months|past month|next week|in January|in March|on a Sunday|on Fridays|every day|two weeks ago|a week ago|a couple of days ago|previous year)\b",
            question,
            re.IGNORECASE,
        )
        relative = match.group(1) if match else None
        if anchor and relative:
            return f"{relative}, interpreted relative to {anchor}."
        if anchor:
            return f"As of {anchor}."
        return relative or "No explicit time window."

    @staticmethod
    def _state_scope(question: str) -> str:
        value = question.casefold()
        if re.search(r"\bcurrent\b|\blatest\b|\bnow\b|\bhow often do I\b", value):
            return "Current state at the task time."
        return "Historical state or event requested by the task."

    @staticmethod
    def _event_scope(question: str) -> str:
        if re.search(
            r"\bupcoming\b|\bplanning\b|\bnext week\b|\bgoing to\b|\bwill\b",
            question,
            re.IGNORECASE,
        ):
            return "Future plan; do not treat it as completed."
        return "Completed or observed history, unless the task explicitly asks for a plan."

    @classmethod
    def _constraints(cls, question: str, intent: str) -> tuple[str, str]:
        value = question.casefold()
        if intent.startswith("Count distinct"):
            required = "Count distinct matching items or completed events within the stated scope."
            excluded = "Duplicate references, future plans, and items outside the stated scope."
        elif intent.startswith("Order"):
            required = "Use dated evidence for every event named by the task."
            excluded = "Undated guesses and events outside the requested time window."
        elif intent.startswith("Compute") or intent.startswith("Locate"):
            required = "Use the applicable values or event dates needed for the calculation."
            excluded = "Unrelated values and events outside the requested scope."
        elif intent.startswith("Resolve"):
            required = "Select the state that applies at the time requested by the task."
            excluded = "Superseded states and updates outside the requested time point."
        elif intent.startswith("Recommend"):
            required = "Use only history that constrains the requested recommendation."
            excluded = "Treating the future plan as an already completed event."
        else:
            required = "Use direct historical statements about the target entity."
            excluded = "Similar but different entities, events, or time periods."
        explicit = re.search(r"\bexcluding\s+(.+?)(?:[?.]|$)", question, re.IGNORECASE)
        if explicit:
            excluded = f"{explicit.group(1).strip()}; also exclude duplicate references."
        if "initially" in value:
            excluded = "Later additions or updates; use only the initial state."
        return required, excluded

    def build(
        self,
        task: OnlineTask,
        *,
        agent_features: Mapping[str, Scalar],
    ) -> ContextState:
        intent_description = self._intent(task.question)
        required, excluded = self._constraints(task.question, intent_description)
        return ContextState(
            task_id=task.task_id,
            domain="longmemeval",
            language="en-US",
            temporal_anchor=task.temporal_anchor,
            task_intent=task_intent(task.question),
            target_entities=self._entities(task.question),
            constraints={
                "task_intent_description": intent_description,
                "time_scope": self._time_scope(task.question, task.temporal_anchor),
                "state_scope": self._state_scope(task.question),
                "event_scope": self._event_scope(task.question),
                "must_satisfy": required,
                "must_exclude": excluded,
            },
            environment_features={},
            agent_features={},
            context_version=self.version,
        )


__all__ = ["LongMemEvalContextAdapter"]
