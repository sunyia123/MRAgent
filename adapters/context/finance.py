from __future__ import annotations

from typing import Mapping

from adapters.context.base import detect_language, target_entities, task_intent
from experience_control.core.context import ContextState, Scalar
from experience_control.core.models import OnlineTask


FINANCE_FIELDS = (
    "market_phase",
    "trend",
    "volatility",
    "volume_state",
    "event_type",
    "pricing_phase",
    "forecast_horizon",
    "risk_state",
)


class FinanceContextAdapter:
    version = "finance-context-v1"

    def __init__(self, environment: Mapping[str, Scalar] | None = None):
        self.environment = {
            key: value
            for key, value in dict(environment or {}).items()
            if key in FINANCE_FIELDS
        }

    def build(
        self,
        task: OnlineTask,
        *,
        agent_features: Mapping[str, Scalar],
    ) -> ContextState:
        language = detect_language(task.question)
        return ContextState(
            task_id=task.task_id,
            domain="finance",
            language=language,  # type: ignore[arg-type]
            temporal_anchor=task.temporal_anchor,
            task_intent=task_intent(task.question),
            target_entities=target_entities(task.question),
            constraints={"forecast_horizon": self.environment.get("forecast_horizon")},
            environment_features=dict(self.environment),
            agent_features=dict(agent_features),
            context_version=self.version,
        )


__all__ = ["FINANCE_FIELDS", "FinanceContextAdapter"]
