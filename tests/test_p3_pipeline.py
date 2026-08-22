import json

from experience_control.core.config import SelectionConfig
from experience_control.core.models import CandidatePool, MemoryBundle
from experience_control.core.pipeline import (
    ExperienceControlPipeline,
    SelectionPipelineResult,
)
from experience_control.selection.controller import SelectionController
from experience_control.task.brief_builder import TaskBriefBuilder


class BriefModel:
    def __init__(self):
        self.calls = 0

    def chat_markdown(self, messages, *, temperature):
        self.calls += 1
        return (
            "目标：确认事件\n已经确认：\n- 无\n仍需查清：\n- 时间\n需要排除：\n- 无"
        )


def test_pipeline_stops_after_selection_and_does_not_answer_question():
    model = BriefModel()
    candidate = MemoryBundle(
        "M1", "事件", "事件摘要", None, ("S1",), ("S1:1",), ("历史原文",)
    )
    candidate_pool = CandidatePool("q1", (candidate,), 1, "frozen", "commit")
    pipeline = ExperienceControlPipeline(
        TaskBriefBuilder(model),
        SelectionController(
            SelectionConfig(
                mode="similarity_topk",
                max_selected_items=1,
                max_selected_tokens=1,
            ),
            token_counter=lambda _: 1,
        ),
    )

    result = pipeline.select("发生了什么？", candidate_pool)

    assert result.task_brief_result.task_brief.task_id == "q1"
    assert result.selection_run.selected_bundles == (candidate,)
    assert result.model_call_count == 1
    assert not hasattr(result, "answer")
    assert SelectionPipelineResult.from_dict(
        json.loads(json.dumps(result.to_dict()))
    ) == result
