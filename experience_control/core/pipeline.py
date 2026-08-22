from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from experience_control.core.models import CandidatePool
from experience_control.selection.common import SelectionRun
from experience_control.selection.controller import SelectionController
from experience_control.task.brief_builder import TaskBriefBuilder, TaskBriefResult


@dataclass(frozen=True)
class SelectionPipelineResult:
    task_brief_result: TaskBriefResult
    selection_run: SelectionRun

    @property
    def model_call_count(self) -> int:
        return (
            self.task_brief_result.model_call_count
            + self.selection_run.model_call_count
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_brief_result": self.task_brief_result.to_dict(),
            "selection_run": self.selection_run.to_dict(),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "SelectionPipelineResult":
        return cls(
            task_brief_result=TaskBriefResult.from_dict(value["task_brief_result"]),
            selection_run=SelectionRun.from_dict(value["selection_run"]),
        )


class ExperienceControlPipeline:
    """Prepare a task and select experiences; answering remains a Reader role."""

    def __init__(
        self,
        brief_builder: TaskBriefBuilder,
        selection_controller: SelectionController,
    ):
        self.brief_builder = brief_builder
        self.selection_controller = selection_controller

    def select(
        self,
        question: str,
        candidate_pool: CandidatePool,
        *,
        temporal_anchor: str | None = None,
    ) -> SelectionPipelineResult:
        brief_result = self.brief_builder.build(
            question,
            temporal_anchor=temporal_anchor,
            task_id=candidate_pool.task_id,
        )
        selection_run = self.selection_controller.run(
            brief_result.task_brief, candidate_pool
        )
        return SelectionPipelineResult(brief_result, selection_run)
