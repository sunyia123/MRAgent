from experience_control.core.config import ExperienceControlConfig, PROMPT_VERSIONS
from experience_control.core.models import MemoryBundle, TaskBrief
from experience_control.core.task_brief import build_task_brief
from experience_control.rendering.memory_card import render_memory_card
from experience_control.rendering.reader_prompt import render_reader_prompt
from experience_control.rendering.task_brief import render_task_brief


def test_models_render_as_natural_markdown_without_retrieval_scores():
    config = ExperienceControlConfig()
    task = TaskBrief(
        task_id="q1",
        objective="Count visits",
        known_information=(),
        unresolved_requirements=("Find every visit",),
        exclusions=("Future plans",),
        temporal_anchor="2023-03-31",
        raw_question="How many visits were there?",
    )
    bundle = MemoryBundle(
        memory_id="M-D1:1",
        title="Visit",
        summary="A visit happened.",
        timestamp="2023-03-20",
        source_session_ids=("D1",),
        source_turn_ids=("D1:1",),
        source_texts=("user:I visited the doctor.",),
        retrieval_scores={"fusion": 9.9},
    )

    assert config.enabled is False
    assert PROMPT_VERSIONS["fixed_reader"] == "fixed-reader-v1"
    assert "# 当前任务" in render_task_brief(task)
    assert "原始 turn D1:1" in render_memory_card(bundle)
    reader_prompt = render_reader_prompt(task, (bundle,))
    assert "How many visits were there?" in reader_prompt
    assert "9.9" not in reader_prompt
    assert "retrieval" not in reader_prompt.lower()


def test_task_brief_builder_accepts_only_online_question_context():
    task = build_task_brief("What happened?", temporal_anchor="2023-03-31")

    assert task.raw_question == "What happened?"
    assert task.temporal_anchor == "2023-03-31"
    assert task.known_information == ()
