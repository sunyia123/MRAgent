import json

import pytest

from experience_control.evaluation import (
    JudgeRunner,
    MarkdownCallResult,
    RoleTrackedMarkdownModel,
    UsageRecord,
    UsageRecorder,
    compute_task_metrics,
)


class SequenceJudgeModel:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def chat_markdown(self, messages, *, temperature):
        self.calls.append((messages, temperature))
        return next(self.responses)


def test_usage_recorder_keeps_roles_separate_and_preserves_null_tokens(tmp_path):
    recorder = UsageRecorder(tmp_path / "usage.jsonl")
    recorder.record(UsageRecord("q1", "selector", 1, 12, 3, 0, 0.4))
    recorder.record(UsageRecord("q2", "selector", 2, None, None, 1, 0.6))
    recorder.record(UsageRecord("q1", "reader", 1, 8, 4, 0, 0.2))

    summaries = recorder.summarize()

    assert set(summaries) == {"selector", "reader"}
    assert summaries["selector"].request_count == 3
    assert summaries["selector"].retries == 1
    assert summaries["selector"].latency_seconds == pytest.approx(1.0)
    assert summaries["selector"].prompt_tokens is None
    assert summaries["selector"].completion_tokens is None
    assert summaries["reader"].prompt_tokens == 8
    assert summaries["selector"].cost_cny is None
    assert len(recorder.records()) == 3


def test_role_tracked_model_records_provider_usage_and_returns_markdown(
    tmp_path, monkeypatch
):
    model = SequenceJudgeModel(
        [MarkdownCallResult("判断：纳入", 21, 4, retries=1, cost_cny=0.03)]
    )
    recorder = UsageRecorder(tmp_path / "usage.jsonl")
    clock = iter((5.0, 5.75))
    monkeypatch.setattr(
        "experience_control.evaluation.usage_recorder.perf_counter",
        lambda: next(clock),
    )
    tracked = RoleTrackedMarkdownModel(
        model,
        task_id="q-selector",
        role="selector",
        usage_recorder=recorder,
        evidence_target="集合选择主结果",
    )

    response = tracked.chat_markdown(
        [{"role": "user", "content": "# 判断"}], temperature=0.1
    )

    assert response == "判断：纳入"
    usage = recorder.records()[0]
    assert usage.task_id == "q-selector"
    assert usage.role == "selector"
    assert usage.request_count == 2
    assert usage.retries == 1
    assert usage.prompt_tokens == 21
    assert usage.completion_tokens == 4
    assert usage.evidence_target == "集合选择主结果"
    assert usage.cost_cny == pytest.approx(0.03)
    assert usage.latency_seconds == pytest.approx(0.75)


def test_role_tracked_model_preserves_unknown_tokens(tmp_path):
    model = SequenceJudgeModel(["自然语言 Markdown"])
    recorder = UsageRecorder(tmp_path / "usage.jsonl")
    tracked = RoleTrackedMarkdownModel(
        model,
        task_id="q-reader",
        role="reader",
        usage_recorder=recorder,
    )

    assert (
        tracked.chat_markdown([], temperature=0.1) == "自然语言 Markdown"
    )
    usage = recorder.records()[0]
    assert usage.prompt_tokens is None
    assert usage.completion_tokens is None


def test_role_tracked_model_consumes_provider_usage(tmp_path):
    class ProviderModel(SequenceJudgeModel):
        def __init__(self):
            super().__init__(["完成"])
            self.usage = {
                "prompt_tokens": 9,
                "completion_tokens": 1,
                "retries": 0,
            }

        def consume_markdown_usage(self):
            value = self.usage
            self.usage = None
            return value

    recorder = UsageRecorder(tmp_path / "usage.jsonl")
    tracked = RoleTrackedMarkdownModel(
        ProviderModel(),
        task_id="q-reviewer",
        role="reviewer",
        usage_recorder=recorder,
    )

    assert tracked.chat_markdown([], temperature=0.1) == "完成"
    usage = recorder.records()[0]
    assert usage.prompt_tokens == 9
    assert usage.completion_tokens == 1


def test_role_tracked_model_records_failed_provider_attempt(tmp_path):
    class FailingProvider:
        def chat_markdown(self, messages, *, temperature):
            raise RuntimeError("provider failed")

        def consume_markdown_usage(self):
            return {
                "prompt_tokens": None,
                "completion_tokens": None,
                "retries": 1,
            }

    recorder = UsageRecorder(tmp_path / "usage.jsonl")
    tracked = RoleTrackedMarkdownModel(
        FailingProvider(),
        task_id="q-failed",
        role="reader",
        usage_recorder=recorder,
    )

    with pytest.raises(RuntimeError, match="provider failed"):
        tracked.chat_markdown([], temperature=0.1)

    usage = recorder.records()[0]
    assert usage.request_count == 2
    assert usage.retries == 1
    assert usage.prompt_tokens is None


def test_judge_consumes_plain_provider_usage(tmp_path):
    class ProviderJudge(SequenceJudgeModel):
        def __init__(self):
            super().__init__(["判定：正确\n理由：语义一致。"])
            self.usage = {
                "prompt_tokens": 14,
                "completion_tokens": 3,
                "retries": 0,
            }

        def consume_markdown_usage(self):
            value = self.usage
            self.usage = None
            return value

    recorder = UsageRecorder(tmp_path / "usage.jsonl")
    runner = JudgeRunner(
        ProviderJudge(), tmp_path / "judge.jsonl", usage_recorder=recorder
    )

    runner.evaluate_offline(
        task_id="q-provider",
        question="去了哪里？",
        reference_answer="上海",
        predicted_answer="上海",
    )

    usage = recorder.records()[0]
    assert usage.prompt_tokens == 14
    assert usage.completion_tokens == 3


def test_judge_records_custom_role_evidence_and_provider_cost(tmp_path):
    recorder = UsageRecorder(tmp_path / "usage.jsonl")
    runner = JudgeRunner(
        SequenceJudgeModel(
            [
                MarkdownCallResult(
                    "判定：正确\n理由：语义一致。",
                    14,
                    3,
                    cost_cny=0.02,
                )
            ]
        ),
        tmp_path / "judge.jsonl",
        usage_recorder=recorder,
        usage_role="intervention_judge",
        evidence_target="受控重放结果依赖判定",
    )

    runner.evaluate_offline(
        task_id="q-intervention",
        question="去了哪里？",
        reference_answer="上海",
        predicted_answer="上海",
    )

    usage = recorder.records()[0]
    assert usage.role == "intervention_judge"
    assert usage.evidence_target == "受控重放结果依赖判定"
    assert usage.cost_cny == pytest.approx(0.02)


def test_offline_judge_retries_markdown_parse_records_usage_and_caches(
    tmp_path, monkeypatch
):
    model = SequenceJudgeModel(
        [
            MarkdownCallResult("无法判断", 10, 2, retries=1),
            MarkdownCallResult("判定：正确\n理由：答案语义一致。", 20, 3),
        ]
    )
    recorder = UsageRecorder(tmp_path / "usage.jsonl")
    clock = iter((10.0, 12.5))
    monkeypatch.setattr(
        "experience_control.evaluation.judge_runner.perf_counter", lambda: next(clock)
    )
    runner = JudgeRunner(model, tmp_path / "judge.jsonl", usage_recorder=recorder)

    first = runner.evaluate_offline(
        task_id="q1",
        question="去了哪里？",
        reference_answer="上海",
        predicted_answer="去了上海。",
    )
    second = runner.evaluate_offline(
        task_id="q1",
        question="去了哪里？",
        reference_answer="上海",
        predicted_answer="去了上海。",
    )

    assert first.correct is True
    assert first.cached is False
    assert second.cached is True
    assert len(model.calls) == 2
    assert "# 离线答案评价" in model.calls[0][0][1]["content"]
    assert "标准答案" in model.calls[0][0][1]["content"]
    assert "json" not in model.calls[0][0][1]["content"].lower()
    usage = recorder.records()
    assert len(usage) == 1
    assert usage[0].role == "judge"
    assert usage[0].request_count == 3
    assert usage[0].retries == 2
    assert usage[0].prompt_tokens == 30
    assert usage[0].completion_tokens == 5
    assert usage[0].latency_seconds == pytest.approx(2.5)
    assert len((tmp_path / "judge.jsonl").read_text(encoding="utf-8").splitlines()) == 1


def test_judge_plain_markdown_response_records_null_tokens(tmp_path):
    model = SequenceJudgeModel(["判定：错误\n理由：回答与标准答案不符。"])
    recorder = UsageRecorder(tmp_path / "usage.jsonl")
    runner = JudgeRunner(model, tmp_path / "judge.jsonl", usage_recorder=recorder)

    result = runner.evaluate_offline(
        task_id="q2",
        question="去了哪里？",
        reference_answer="上海",
        predicted_answer="北京",
    )

    assert result.correct is False
    usage = recorder.records()[0]
    assert usage.prompt_tokens is None
    assert usage.completion_tokens is None
    assert usage.request_count == 1
    assert usage.retries == 0
    assert not hasattr(runner, "evaluate_online")
    cached_input = json.loads(
        (tmp_path / "judge.jsonl").read_text(encoding="utf-8")
    )["input"]
    assert cached_input["reference_answer"] == "上海"


def test_task_metrics_are_offline_and_dataset_independent():
    metrics = compute_task_metrics(
        task_id="q3",
        predicted_answer="A shell necklace",
        reference_answer="the shell necklace",
        predicted_session_ids=("D1", "D9"),
        reference_session_ids=("D1", "D2"),
        predicted_turn_ids=("D1:2",),
        reference_turn_ids=("D1:2",),
    )

    assert metrics.answer_f1 == pytest.approx(1.0)
    assert metrics.judge_correct is None
    assert metrics.session_evidence_recall == pytest.approx(0.5)
    assert metrics.turn_evidence_recall == pytest.approx(1.0)
