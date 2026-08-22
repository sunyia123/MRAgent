from experience_control.core.models import (
    MemoryBundle,
    ReaderResult,
    TaskBrief,
)
from experience_control.feedback.contribution_reviewer import ContributionReviewer
from experience_control.feedback.reflection_writer import ReflectionWriter
from experience_control.feedback.update_policy import FeedbackUpdatePolicy
from experience_control.storage.sidecar_store import SidecarStore


class QueueModel:
    def __init__(self, responses):
        self.responses = list(responses)
        self.messages = []

    def chat_markdown(self, messages, *, temperature):
        self.messages.append(messages)
        return self.responses.pop(0)


def _bundle(memory_id="M-D1:1"):
    return MemoryBundle(
        memory_id,
        "visit",
        "A visit happened.",
        "2023-03-03",
        ("D1",),
        ("D1:1",),
        ("user:I visited on March 3.",),
    )


def _task():
    return TaskBrief(
        "q1", "确认日期", (), ("确认一次就诊日期",), ("计划事项",), None, "When was the visit?"
    )


def test_contribution_reviewer_retries_and_labels_every_selected_memory_once():
    model = QueueModel(
        [
            "无法解析",
            "## 记忆 M-D1:1\n判断：有帮助\n依据：Reader 引用了该日期。\n以后如何使用：用于确认已完成事件的日期。",
        ]
    )
    result = ReaderResult("March 3", ("M-D1:1",), "cited", "raw")
    review = ContributionReviewer(model).review(
        _task(), (_bundle(),), result, result_correct=True
    )

    assert review.attempts == 2
    assert review.items[0].label == "有帮助"
    assert len(model.messages) == 2


def test_reflection_update_writes_only_sanitized_sidecar_and_preserves_bundle(tmp_path):
    bundle = _bundle()
    original = bundle.to_dict()
    review_model = QueueModel(
        ["## 记忆 M-D1:1\n判断：造成误导\n依据：日期与结果冲突。\n以后如何使用：未来计划问题应排除。"]
    )
    review = ContributionReviewer(review_model).review(
        _task(), (bundle,), ReaderResult("wrong", (), "", "raw"), result_correct=False
    ).items[0]
    reflection_model = QueueModel(
        [
            "使用说明：只用于已经完成的就诊，不用于未来计划。\n优先级变化：0\n关系：\n- avoid_for：M-D2:1 — 未来计划"
        ]
    )
    update = ReflectionWriter(reflection_model).write(
        _task(), bundle, review, result_correct=False
    )
    snapshot = FeedbackUpdatePolicy(SidecarStore(tmp_path)).apply(
        _task(), review, update, reference_answer="March 3"
    )

    assert snapshot.priority_delta == -1
    assert snapshot.relations[0].relation_type == "avoid_for"
    assert bundle.to_dict() == original
    persisted = (tmp_path / "memory_versions.jsonl").read_text(encoding="utf-8")
    assert "When was the visit?" not in persisted
    assert "March 3" not in persisted


def test_sidecar_rejects_full_question_or_reference_answer(tmp_path):
    task = _task()
    review_model = QueueModel(
        ["## 记忆 M-D1:1\n判断：有帮助\n依据：used\n以后如何使用：date questions"]
    )
    review = ContributionReviewer(review_model).review(
        task, (_bundle(),), ReaderResult("March 3", (), "", "raw"), result_correct=True
    ).items[0]
    reflection_model = QueueModel(
        [f"使用说明：{task.raw_question}\n优先级变化：1\n关系：无"]
    )
    update = ReflectionWriter(reflection_model).write(
        task, _bundle(), review, result_correct=True
    )

    import pytest

    with pytest.raises(ValueError, match="forbidden"):
        FeedbackUpdatePolicy(SidecarStore(tmp_path)).apply(task, review, update)


def test_reflection_writer_retries_invalid_markdown():
    model = QueueModel(
        [
            "无法解析",
            "使用说明：仅用于已完成事件。\n优先级变化：1\n关系：无",
        ]
    )
    review = ContributionReviewer(
        QueueModel(
            ["## 记忆 M-D1:1\n判断：有帮助\n依据：used\n以后如何使用：已完成事件"]
        )
    ).review(
        _task(),
        (_bundle(),),
        ReaderResult("March 3", ("M-D1:1",), "", "raw"),
        result_correct=True,
    ).items[0]

    update = ReflectionWriter(model, max_retries=1).write(
        _task(), _bundle(), review, result_correct=True
    )

    assert update.priority_delta == 1
    assert len(model.messages) == 2
