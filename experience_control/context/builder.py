from __future__ import annotations

from typing import Mapping

from adapters.context.base import ContextAdapter
from experience_control.core.context import ContextState, Scalar
from experience_control.core.models import OnlineTask


class ContextBuilder:
    """Build one leak-free task context with deterministic dataset adapters."""

    def __init__(self, adapter: ContextAdapter):
        self.adapter = adapter

    def build(
        self,
        task: OnlineTask,
        *,
        agent_features: Mapping[str, Scalar] | None = None,
    ) -> ContextState:
        return self.adapter.build(task, agent_features=agent_features or {})


__all__ = ["ContextBuilder"]
