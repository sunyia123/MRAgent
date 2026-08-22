from experience_control.core.models import MemoryBundle, TaskBrief
from experience_control.task.brief_builder import TaskBriefBuilder
from experience_control.task.brief_updater import TaskBriefUpdater


class SequenceModel:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def chat_markdown(self, messages, *, temperature):
        self.calls.append((messages, temperature))
        return next(self.responses)


def test_task_brief_builder_retries_invalid_markdown_and_preserves_raw_attempts():
    model = SequenceModel(
        [
            "目标：\n已经确认：\n- 无\n仍需查清：\n- 日期\n需要排除：\n- 无",
            (
                "目标：确认访问发生的日期\n\n已经确认：\n- 问题询问一次访问\n\n"
                "仍需查清：\n- 访问日期\n\n需要排除：\n- 未来计划"
            ),
        ]
    )
    result = TaskBriefBuilder(model).build(
        "访问发生在什么时候？", temporal_anchor="2023-03-31", task_id="q1"
    )

    assert result.task_brief.task_id == "q1"
    assert result.task_brief.objective == "确认访问发生的日期"
    assert result.task_brief.unresolved_requirements == ("访问日期",)
    assert result.model_call_count == 2
    assert len(result.raw_attempts) == 2
    assert "无法按约定读取" in model.calls[1][0][-1]["content"]


def test_task_brief_updater_uses_selected_summaries_and_updates_remaining_need():
    task = TaskBrief(
        "q1",
        "确认访问发生的日期",
        (),
        ("访问日期",),
        ("未来计划",),
        None,
        "访问发生在什么时候？",
    )
    bundle = MemoryBundle(
        "M1",
        "一次访问",
        "访问发生在 3 月。",
        None,
        ("S1",),
        ("S1:1",),
        ("不应进入简报更新器的原始文本",),
        retrieval_scores={"fusion": 99.0},
    )
    model = SequenceModel(
        [
            (
                "目标：确认访问发生的日期\n\n已经确认：\n- 已覆盖月份\n\n"
                "仍需查清：\n- 具体日期\n\n需要排除：\n- 未来计划"
            )
        ]
    )
    result = TaskBriefUpdater(model).update(task, (bundle,))
    prompt = model.calls[0][0][1]["content"]

    assert result.task_brief.known_information == ("已覆盖月份",)
    assert result.task_brief.unresolved_requirements == ("具体日期",)
    assert "M1｜一次访问：访问发生在 3 月。" in prompt
    assert "99.0" not in prompt
    assert "不应进入简报更新器的原始文本" not in prompt

