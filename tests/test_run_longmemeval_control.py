import json
import pytest

from experience_control.core.config import SelectionConfig
from experience_control.core.models import CandidatePool, MemoryBundle, OnlineTask
from experience_control.storage.candidate_pool_store import CandidatePoolStore
from experiments.run_longmemeval_control import (
    LongMemEvalControlRunner,
    LongMemEvalMethodConfig,
    default_method_configs,
)


def write_manifest(path, *, split="development", development_only=True):
    path.write_text(
        json.dumps(
            {
                "dataset": "LongMemEval",
                "split": split,
                "status": "frozen",
                "freeze_boundary": {"development_only": development_only},
                "ids": ["q1"],
            }
        ),
        encoding="utf-8",
    )


def make_pool(tmp_path, *, metadata=None, embedding_scores=None):
    embedding_scores = embedding_scores or {}
    candidates = tuple(
        MemoryBundle(
            f"M{index}",
            f"title {index}",
            f"summary {index}",
            None,
            ("S1",),
            (f"D1:{index}",),
            (f"history {index}",),
            retrieval_scores={"embedding": embedding_scores.get(index, 0.0)},
            metadata=metadata or {},
        )
        for index in (1, 2)
    )
    pool = CandidatePool("q1", candidates, 2, "frozen", "commit")
    directory = tmp_path / "pools"
    CandidatePoolStore().freeze(directory / "q1.json", pool)
    return directory


class BoundaryAdapter:
    def __init__(self, events):
        self.events = events

    def online_tasks(self, ids):
        self.events.append("online_tasks")
        assert ids == {"q1"}
        return [OnlineTask("q1", "q1", "what happened?", None, ())]

    def eval_labels(self, ids):
        self.events.append("eval_labels")
        assert ids == {"q1"}
        return {
            "q1": {
                "answer": "gold",
                "answer_session_ids": ["S1"],
                "question_type": "single-session-user",
                "turn_evidence": [],
            }
        }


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


def brief():
    return (
        "目标：find the event\n已经确认：\n- 无\n"
        "仍需查清：\n- event\n需要排除：\n- 无"
    )


def decision(action="排除", continuation="是"):
    return (
        f"处理：{action}\n替换目标：无\n是否继续检查候选：{continuation}\n\n"
        "理由：相关性判断。\n补全或修正的信息：无\n仍缺信息：event"
    )


def reader(answer="unknown"):
    return f"答案：{answer}\n使用的记忆：无\n依据：给定记忆不足。"


def make_runner(
    tmp_path,
    adapter,
    factory,
    *,
    manifest_name="dev.json",
    configs=None,
    pool_dir=None,
    frozen_fullturn_path=None,
):
    return LongMemEvalControlRunner(
        manifest_path=tmp_path / manifest_name,
        adapter=adapter,
        candidate_pool_dir=pool_dir or tmp_path / "unused-pools",
        raw_log_path=tmp_path / "raw.jsonl",
        usage_log_path=tmp_path / "usage.jsonl",
        model_factory=factory,
        method_configs=configs,
        frozen_fullturn_path=frozen_fullturn_path,
    )


def test_main_test_is_rejected_before_adapter_data_or_model_access(tmp_path):
    write_manifest(tmp_path / "main.json", split="main_test", development_only=False)
    touched = []

    class ExplodingAdapter:
        def online_tasks(self, ids):
            touched.append("data")
            raise AssertionError("must not read data")

    runner = make_runner(
        tmp_path,
        ExplodingAdapter(),
        lambda role, task_id: touched.append("model"),
        manifest_name="main.json",
    )

    with pytest.raises(ValueError, match="development-only"):
        runner.run(("D0",))
    assert touched == []


def test_explicit_unseen_main_test_uses_formal_condition_names(tmp_path):
    (tmp_path / "main.json").write_text(
        json.dumps(
            {
                "dataset": "LongMemEval",
                "split": "main_test",
                "status": "frozen_unseen",
                "freeze_boundary": {
                    "unseen_main_test": True,
                    "allowed_for_prompt_or_threshold_tuning": False,
                },
                "ids": ["q1"],
            }
        ),
        encoding="utf-8",
    )
    events = []
    fixed_reader = SequenceModel("reader", [reader()], events)
    runner = LongMemEvalControlRunner(
        manifest_path=tmp_path / "main.json",
        adapter=BoundaryAdapter(events),
        candidate_pool_dir=tmp_path / "unused-pools",
        raw_log_path=tmp_path / "raw.jsonl",
        usage_log_path=tmp_path / "usage.jsonl",
        model_factory=lambda role, task_id: fixed_reader,
        condition_names={f"D{index}": f"L{index}" for index in range(7)},
        run_metadata={"git_commit": "formal-commit"},
        expected_split="main_test",
    )

    result = runner.run(("D0",))

    assert result["split"] == "main_test"
    assert result["online_results"][0]["condition_id"] == "L0"
    assert result["offline_results"][0]["condition_id"] == "L0"
    assert result["online_results"][0]["run_task_id"] == "L0:q1"


def test_eval_labels_load_only_after_reader_and_roles_are_separate(tmp_path):
    write_manifest(tmp_path / "dev.json")
    pool_dir = make_pool(tmp_path)
    events = []
    selector = SequenceModel(
        "selector", [brief(), decision("排除", "否")], events
    )
    fixed_reader = SequenceModel("reader", [reader()], events)
    models = {"selector": selector, "reader": fixed_reader}
    runner = make_runner(
        tmp_path,
        BoundaryAdapter(events),
        lambda role, task_id: models[role],
        pool_dir=pool_dir,
    )

    result = runner.run(("D3",))

    assert events == [
        "online_tasks",
        "selector",
        "selector",
        "reader",
        "eval_labels",
    ]
    assert result["online_results"][0]["selected_memory_ids"] == []
    all_prompts = json.dumps(selector.calls + fixed_reader.calls, ensure_ascii=False)
    assert "single-session-user" not in all_prompts
    assert "gold" not in all_prompts
    usage_roles = [
        json.loads(line)["role"]
        for line in (tmp_path / "usage.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert usage_roles == ["selector", "selector", "reader"]
    usage_task_ids = {
        json.loads(line)["task_id"]
        for line in (tmp_path / "usage.jsonl").read_text(encoding="utf-8").splitlines()
    }
    assert usage_task_ids == {"D3:q1"}


def test_online_pool_with_eval_metadata_is_rejected_before_model_access(tmp_path):
    write_manifest(tmp_path / "dev.json")
    pool_dir = make_pool(tmp_path, metadata={"answer": "GOLD_SECRET"})
    events = []
    runner = make_runner(
        tmp_path,
        BoundaryAdapter(events),
        lambda role, task_id: (_ for _ in ()).throw(
            AssertionError("model must not be created")
        ),
        pool_dir=pool_dir,
    )

    with pytest.raises(ValueError, match="forbidden online field"):
        runner.run(("D1",))
    assert events == ["online_tasks"]


def test_d6_matches_d5_actual_and_upper_selector_call_budget(tmp_path):
    write_manifest(tmp_path / "dev.json")
    pool_dir = make_pool(tmp_path)
    events = []
    selector = SequenceModel(
        "selector",
        [
            brief(),
            decision("排除", "是"),
            decision("排除", "是"),
            brief(),
            decision("排除", "否"),
            "相关性：相关\n理由：候选与任务主题相关。",
        ],
        events,
    )
    fixed_reader = SequenceModel("reader", [reader(), reader("history 1")], events)
    models = {"selector": selector, "reader": fixed_reader}
    shared = dict(
        max_candidates=2,
        max_selected_items=2,
        max_selected_tokens=10000,
        max_model_calls=5,
        max_parse_retries=0,
    )
    configs = default_method_configs()
    configs["D5"] = LongMemEvalMethodConfig(
        "D5", SelectionConfig(mode="pair_aware", **shared)
    )
    configs["D6"] = LongMemEvalMethodConfig(
        "D6", SelectionConfig(mode="call_budget_control", **shared)
    )
    runner = make_runner(
        tmp_path,
        BoundaryAdapter(events),
        lambda role, task_id: models[role],
        configs=configs,
        pool_dir=pool_dir,
    )

    result = runner.run(("D5", "D6"))
    d5, d6 = result["online_results"]

    assert d5["selector_call_count"] == 3
    assert d6["selector_call_count"] == 3
    assert d6["selection_trace"]["d5_actual_selector_calls"] == 3
    assert d6["selection_trace"]["shared_upper_selector_calls"] == 6
    assert d6["selection_trace"]["d6_core_selector_calls"] == 1
    assert d6["selection_trace"]["d6_extra_relevance_calls"] == 1
    assert len(d6["extra_relevance_markdown"]) == 1


def test_task_method_cache_replay_does_not_call_models_again(tmp_path):
    write_manifest(tmp_path / "dev.json")
    first_events = []
    models = {
        "reader": SequenceModel("reader", [reader()], first_events),
    }
    adapter = BoundaryAdapter(first_events)
    runner = make_runner(
        tmp_path, adapter, lambda role, task_id: models[role]
    )
    runner.run(("D0",))

    replay_events = []
    replay_runner = make_runner(
        tmp_path,
        BoundaryAdapter(replay_events),
        lambda role, task_id: (_ for _ in ()).throw(
            AssertionError("cache replay must not create a model")
        ),
    )
    result = replay_runner.run(("D0",))

    assert result["online_results"][0]["cache_replay"] is True
    assert replay_events == ["online_tasks", "eval_labels"]
    online_lines = [
        json.loads(line)
        for line in (tmp_path / "raw.jsonl").read_text(encoding="utf-8").splitlines()
        if json.loads(line)["phase"] == "online"
    ]
    assert len(online_lines) == 1
    offline_lines = [
        json.loads(line)
        for line in (tmp_path / "raw.jsonl").read_text(encoding="utf-8").splitlines()
        if json.loads(line)["phase"] == "offline_evaluation"
    ]
    assert len(offline_lines) == 1
    assert result["offline_results"][0]["cache_replay"] is True


def test_d2_requires_frozen_development_fullturn_artifact(tmp_path):
    write_manifest(tmp_path / "dev.json")
    pool_dir = make_pool(tmp_path)
    events = []
    runner = make_runner(
        tmp_path,
        BoundaryAdapter(events),
        lambda role, task_id: (_ for _ in ()).throw(
            AssertionError("D2 boundary must fail before model creation")
        ),
        pool_dir=pool_dir,
    )

    with pytest.raises(ValueError, match="frozen full-turn"):
        runner.run(("D2",))


def test_d2_uses_only_frozen_fullturn_selection_and_reader_model(tmp_path):
    write_manifest(tmp_path / "dev.json")
    pool_dir = make_pool(tmp_path)
    frozen_path = tmp_path / "fullturn.json"
    frozen_path.write_text(
        json.dumps(
            {
                "status": "frozen",
                "split": "development",
                "development_only": True,
                "turn_policy": "full",
                "tasks": {"q1": {"selected_memory_ids": ["M1"]}},
            }
        ),
        encoding="utf-8",
    )
    events = []
    fixed_reader = SequenceModel(
        "reader", ["答案：history 1\n使用的记忆：M1\n依据：frozen pool"], events
    )

    def factory(role, task_id):
        assert role == "reader"
        return fixed_reader

    runner = make_runner(
        tmp_path,
        BoundaryAdapter(events),
        factory,
        pool_dir=pool_dir,
        frozen_fullturn_path=frozen_path,
    )

    result = runner.run(("D2",))

    online = result["online_results"][0]
    assert online["selected_memory_ids"] == ["M1"]
    assert online["selector_call_count"] == 0
    assert events == ["online_tasks", "reader", "eval_labels"]


def test_d1_uses_embedding_similarity_order_inside_frozen_pool(tmp_path):
    write_manifest(tmp_path / "dev.json")
    pool_dir = make_pool(tmp_path, embedding_scores={1: 0.1, 2: 0.9})
    events = []
    fixed_reader = SequenceModel(
        "reader",
        ["答案：history 2\n使用的记忆：M2\n依据：相似度最高"],
        events,
    )
    configs = default_method_configs()
    configs["D1"] = LongMemEvalMethodConfig(
        "D1",
        SelectionConfig(
            mode="similarity_topk",
            similarity_top_k=1,
            max_selected_items=1,
            max_selected_tokens=10000,
        ),
    )
    runner = make_runner(
        tmp_path,
        BoundaryAdapter(events),
        lambda role, task_id: fixed_reader,
        configs=configs,
        pool_dir=pool_dir,
    )

    result = runner.run(("D1",))

    assert result["online_results"][0]["selected_memory_ids"] == ["M2"]
