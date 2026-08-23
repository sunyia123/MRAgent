from __future__ import annotations

from typing import Mapping

from adapters.context.base import target_entities, task_intent, visible_roles
from experience_control.core.context import ContextState, Scalar
from experience_control.core.models import OnlineTask


class LongMemEvalContextAdapter:
    version = "longmemeval-context-v1"

    def build(
        self,
        task: OnlineTask,
        *,
        agent_features: Mapping[str, Scalar],
    ) -> ContextState:
        intent = task_intent(task.question)
        return ContextState(
            task_id=task.task_id,
            domain="longmemeval",
            language="en-US",
            temporal_anchor=task.temporal_anchor,
            task_intent=intent,
            target_entities=target_entities(task.question),
            constraints={
                "question_time": task.temporal_anchor,
                "temporal_reasoning_required": intent in {"temporal", "knowledge_update"},
            },
            environment_features={
                "conversation_id": task.conversation_id,
                "visible_roles": visible_roles(task),
                "task_stage": "selection",
                "event_phase": "future" if intent == "future_plan" else "observed_history",
            },
            agent_features=dict(agent_features),
            context_version=self.version,
        )


__all__ = ["LongMemEvalContextAdapter"]
