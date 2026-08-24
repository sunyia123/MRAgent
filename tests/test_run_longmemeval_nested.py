import json

import pytest

from experience_control.core.models import OnlineTask
from experiments.run_longmemeval_nested import (
    NestedExperimentConfig,
    NestedLongMemEvalRunner,
    RoutedExplicitModel,
)
from llm.siliconflow_key_router import SiliconFlowKeyRouter


class SequenceModel:
    def __init__(self, role, responses, events):
        self.role = role
        self.responses = iter(responses)
        self.events = events
        self.calls = []

    def chat_markdown(self, messages, *, temperature):
        self.events.append(self.role)
        self.calls.append(messages)
        return next(self.responses)


class CharacterTokenizer:
    is_fast = True

    def __call__(self, text, *, add_special_tokens, return_offsets_mapping):
        assert add_special_tokens is False
        assert return_offsets_mapping is True
        return {
            "input_ids": list(range(len(text))),
            "offset_mapping": [(index, index + 1) for index in range(len(text))],
        }


class RoutedStubLLM:
    def __init__(self, outcome):
        self.outcome = outcome
        self.usage = None

    def chat_markdown(self, messages, *, temperature, model):
        if isinstance(self.outcome, BaseException):
            self.usage = {"retries": 0}
            raise self.outcome
        self.usage = {
            "prompt_tokens": 10,
            "completion_tokens": 2,
            "retries": 0,
        }
        return self.outcome

    def consume_markdown_usage(self):
        usage = self.usage
        self.usage = None
        return usage


def test_routed_model_rotates_only_after_balance_exhaustion():
    balance_error = RuntimeError("balance exhausted")
    balance_error.status_code = 402
    outcomes = {"key-1": balance_error, "key-2": "Answer: OK"}
    created = []
    router = SiliconFlowKeyRouter(["key-1", "key-2"], probe=lambda key: True)
    router.select_key()

    def build(key):
        created.append(key)
        return RoutedStubLLM(outcomes[key])

    model = RoutedExplicitModel(router, build, "test-model")

    assert model.chat_markdown([], temperature=0.1) == "Answer: OK"
    assert created == ["key-1", "key-2"]
    assert model.consume_markdown_usage()["retries"] == 1


def test_routed_model_does_not_rotate_on_rate_limit():
    rate_limit = RuntimeError("rate limited")
    rate_limit.status_code = 429
    created = []
    router = SiliconFlowKeyRouter(["key-1", "key-2"], probe=lambda key: True)
    router.select_key()

    def build(key):
        created.append(key)
        return RoutedStubLLM(rate_limit)

    model = RoutedExplicitModel(router, build, "test-model")

    with pytest.raises(RuntimeError, match="rate limited"):
        model.chat_markdown([], temperature=0.1)
    assert created == ["key-1"]


def _l4_pending():
    return (
        "处理：待组合\n替换目标：无\n是否继续检查候选：是\n\n"
        "理由：单条信息可能不足。\n补全或修正的信息：无\n仍缺信息：另一条经验"
    )


def _reader(answer, ids="无"):
    return f"答案：{answer}\n使用的记忆：{ids}\n依据：按给定记忆回答。"


def test_nested_runner_completes_one_paired_task_before_loading_evaluation(tmp_path):
    events = []
    task = OnlineTask(
        task_id="q1",
        conversation_id="q1",
        question="用户最后去了哪里？",
        temporal_anchor="2026-01-03",
        sessions=(
            {
                "session_id": "official-1",
                "session_index": 1,
                "date": "2026-01-01",
                "turns": [
                    {"turn_id": "D1:1", "role": "user", "content": "计划去北京"},
                    {"turn_id": "D1:2", "role": "assistant", "content": "后来改去上海"},
                ],
            },
        ),
    )
    manifest = {"ids": ["q1"], "dataset": "LongMemEval", "split": "development"}
    models = {
        "l3_selector": SequenceModel(
            "l3_selector",
            [
                "独立判断：可能需要组合\n理由：单条不足。",
                "独立判断：可能需要组合\n理由：单条不足。",
            ],
            events,
        ),
        "l4_selector": SequenceModel(
            "l4_selector", [_l4_pending(), _l4_pending()], events
        ),
        "pair": SequenceModel(
            "pair",
            [
                "最佳联合经验：RT-D1-1, RT-D1-2\n"
                "理由：两条共同说明计划变化。\n"
                "联合后补足的信息：最终地点"
            ],
            events,
        ),
        "l6_control": SequenceModel(
            "l6_control",
            [
                "补充经验：RT-D1-1\n理由：单条可提供部分信息。\n"
                "复核结论：初始地点"
            ],
            events,
        ),
        "reader": SequenceModel(
            "reader",
            [_reader("不知道"), _reader("上海", "RT-D1-1,RT-D1-2"), _reader("北京", "RT-D1-1")],
            events,
        ),
        "judge": SequenceModel(
            "judge",
            [
                "判定：错误\n理由：未回答。",
                "判定：正确\n理由：答案一致。",
                "判定：错误\n理由：地点错误。",
            ],
            events,
        ),
    }

    def evaluation_loader(task_id):
        events.append("evaluation")
        assert task_id == "q1"
        return {
            "answer": "上海",
            "answer_session_ids": ["official-1"],
            "question_type": "knowledge-update",
            "turn_evidence": [{"session_id": "official-1", "turn_index": 1}],
        }

    runner = NestedLongMemEvalRunner(
        manifest=manifest,
        commit="abc123",
        output_root=tmp_path / "run",
        online_tasks=[task],
        evaluation_loader=evaluation_loader,
        embedder=lambda texts: [[float(index + 1), 1.0] for index, _ in enumerate(texts)],
        tokenizer=CharacterTokenizer(),
        model_factory=lambda task_id, role: models[role],
        config=NestedExperimentConfig(candidate_k=12, selected_k=4),
    )

    assert runner.run() == 1

    assert events.index("evaluation") > max(
        index for index, event in enumerate(events) if event == "reader"
    )
    row = json.loads((tmp_path / "run" / "results.jsonl").read_text(encoding="utf-8"))
    assert set(row["methods"]) == {"L0", "L1", "L3", "L4", "L5", "L6", "L7"}
    assert row["methods"]["L5"]["selection_trace"]["extra_model_call_count"] == 1
    assert row["methods"]["L6"]["selection_trace"]["extra_model_call_count"] == 1
    assert row["methods"]["L5"]["reader"]["cache_key"] == row["methods"]["L1"]["reader"]["cache_key"]
    assert row["methods"]["L7"]["reader"]["cache_key"] == row["methods"]["L6"]["reader"]["cache_key"]
    assert len(models["reader"].calls) == 3
    assert len(models["judge"].calls) == 3
    assert row["candidate_diagnostic"]["candidate_hit_at_12"] is True
    assert (tmp_path / "run" / "candidate_pools" / "q1.json").is_file()

    calls_before = sum(len(model.calls) for model in models.values())
    assert runner.run() == 0
    assert sum(len(model.calls) for model in models.values()) == calls_before


def test_main_configuration_is_checked_before_input_or_models(tmp_path):
    from experiments import run_longmemeval_nested as nested

    output = tmp_path / "commit" / "test440"
    try:
        nested._require_main_configuration(output, NestedExperimentConfig())
    except RuntimeError as error:
        assert "freeze_longmemeval_config" in str(error)
    else:
        raise AssertionError("main_test unexpectedly started without frozen config")


def test_runner_isolates_one_task_failure_and_continues_later_tasks(tmp_path):
    tasks = [
        OnlineTask("q1", "q1", "first?", None, ()),
        OnlineTask("q2", "q2", "second?", None, ()),
    ]
    runner = NestedLongMemEvalRunner(
        manifest={
            "ids": ["q1", "q2"],
            "dataset": "LongMemEval",
            "split": "development",
        },
        commit="fixed-commit",
        output_root=tmp_path / "run",
        online_tasks=tasks,
        evaluation_loader=lambda task_id: {},
        embedder=lambda texts: [],
        tokenizer=CharacterTokenizer(),
        model_factory=lambda task_id, role: None,
    )

    def first_pass(task, last_success):
        if task.task_id == "q1":
            raise RuntimeError("isolated failure")
        return {
            "status": "complete",
            "task_id": task.task_id,
            "git_commit": runner.commit,
            "config_hash": runner.config_hash,
        }

    runner._run_task = first_pass
    with pytest.raises(RuntimeError, match="isolated failures"):
        runner.run()

    completed = [
        json.loads(line)["task_id"]
        for line in (tmp_path / "run" / "results.jsonl").read_text(
            encoding="utf-8"
        ).splitlines()
    ]
    assert completed == ["q2"]
    failure = json.loads(
        (tmp_path / "run" / "failures.jsonl").read_text(encoding="utf-8")
    )
    assert failure["task_id"] == "q1"

    runner._run_task = lambda task, last_success: {
        "status": "complete",
        "task_id": task.task_id,
        "git_commit": runner.commit,
        "config_hash": runner.config_hash,
    }
    assert runner.run() == 1
    completed = [
        json.loads(line)["task_id"]
        for line in (tmp_path / "run" / "results.jsonl").read_text(
            encoding="utf-8"
        ).splitlines()
    ]
    assert completed == ["q2", "q1"]
