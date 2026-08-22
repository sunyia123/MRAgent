import json

import pytest

from experience_control.core.models import (
    CandidatePool,
    MemoryBundle,
    MemoryRelation,
    OnlineTask,
    ReaderResult,
    TaskBrief,
)
from experience_control.evaluation.judge_runner import JudgeResult
from experience_control.feedback.contribution_reviewer import (
    ContributionItem,
    ContributionReview,
)
from experience_control.feedback.reflection_writer import ReflectionUpdate
from experience_control.storage.sidecar_store import SidecarStore
from experiments.run_locomo_control import (
    ControlSelection,
    LocomoControlRunner,
    LocomoRuntime,
)


def _manifest(path, *, split="development"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "dataset": "LoCoMo",
                "split": split,
                "status": "frozen",
                "freeze_boundary": {"development_only": split == "development"},
                "ids": ["conv-26", "conv-30"] if split == "development" else ["conv-x"],
            }
        ),
        encoding="utf-8",
    )


def _bundle(memory_id):
    return MemoryBundle(
        memory_id,
        memory_id,
        f"fact-{memory_id}",
        None,
        ("D1",),
        ("D1:1",),
        (f"fact-{memory_id}",),
    )


def _question(conversation_id, task_id):
    return OnlineTask(task_id, conversation_id, f"question-{task_id}", None, ())


class Harness:
    def __init__(self, *, leaking=False):
        self.events = []
        self.factory_calls = 0
        self.loader_calls = 0
        self.leaking = leaking
        self.sidecar_versions_seen = []

    def loader(self, conversation_id):
        self.loader_calls += 1
        return [_question(conversation_id, f"{conversation_id}-q1"), _question(conversation_id, f"{conversation_id}-q2")]

    def eval_label(self, conversation_id, task_id):
        self.events.append((task_id, "eval_label"))
        return {"answer": f"answer-{task_id}", "evidence": ["D1:1"]}

    def factory(self, method, conversation_id, sidecar, usage_path):
        self.factory_calls += 1

        def upstream(online):
            self.events.append((online.task_id, "upstream"))
            return ReaderResult("predicted", (), "reason", "raw")

        def build_pool(online, store):
            self.events.append((online.task_id, "pool"))
            self.sidecar_versions_seen.append(store.get("m1").version)
            return CandidatePool(online.task_id, (_bundle("m1"), _bundle("m2")), 2, "fixed", "commit")

        def select(online, pool):
            self.events.append((online.task_id, "selector"))
            task = TaskBrief(online.task_id, online.question, (), (), (), None, online.question)
            return ControlSelection(task, pool.candidates, {"mode": "pair_aware"})

        def read(task, bundles):
            self.events.append((task.task_id, "reader"))
            return ReaderResult("predicted", tuple(bundle.memory_id for bundle in bundles), "reason", "raw")

        def judge(task_id, question, reference_answer, predicted_answer):
            benchmark_task_id = task_id.split(":", 1)[-1]
            self.events.append((benchmark_task_id, "judge"))
            return JudgeResult(task_id, True, "correct", "raw")

        def review(task, bundles, reader_result, correct):
            self.events.append((task.task_id, "reviewer"))
            return ContributionReview(
                tuple(
                    ContributionItem(bundle.memory_id, "有帮助", "used", "use")
                    for bundle in bundles
                ),
                "raw",
                1,
            )

        def reflect(task, bundle, item, correct):
            self.events.append((task.task_id, f"reflection:{bundle.memory_id}"))
            if self.leaking == "answer":
                note = f"answer-{task.task_id}"
            elif self.leaking == "prediction":
                note = "predicted"
            elif self.leaking:
                note = task.raw_question
            else:
                note = f"note-{bundle.memory_id}"
            return ReflectionUpdate(
                bundle.memory_id,
                note,
                1,
                (MemoryRelation("combine_with", "other", "related"),),
                "raw",
            )

        return LocomoRuntime(upstream, build_pool, select, read, judge, review, reflect)


def _runner(tmp_path, harness):
    manifest = tmp_path / "dev.json"
    _manifest(manifest)
    order = {
        conversation_id: (f"{conversation_id}-q1", f"{conversation_id}-q2")
        for conversation_id in ("conv-26", "conv-30")
    }
    return LocomoControlRunner(
        manifest_path=manifest,
        output_root=tmp_path / "runs",
        question_loader=harness.loader,
        eval_label_loader=harness.eval_label,
        runtime_factory=harness.factory,
        question_order=order,
        prompt_versions={"selector": "v1", "reader": "v1", "reviewer": "v1"},
        experiment_config={"candidate_k": 2, "max_selected_items": 2},
    )


def test_main_test_and_unknown_conversation_rejected_before_loading(tmp_path):
    manifest = tmp_path / "test.json"
    _manifest(manifest, split="main_test")
    harness = Harness()
    order = {"conv-26": (), "conv-30": ()}

    with pytest.raises(ValueError, match="frozen development"):
        LocomoControlRunner(
            manifest_path=manifest,
            output_root=tmp_path / "runs",
            question_loader=harness.loader,
            eval_label_loader=harness.eval_label,
            runtime_factory=harness.factory,
            question_order=order,
            prompt_versions={"reader": "v1"},
            experiment_config={"candidate_k": 2},
        )
    assert harness.loader_calls == harness.factory_calls == 0

    runner = _runner(tmp_path / "second", harness)
    with pytest.raises(ValueError, match="outside"):
        runner.run("E4", "conv-x")
    assert harness.loader_calls == harness.factory_calls == 0


def test_online_fields_are_rejected_before_runtime_loading(tmp_path):
    harness = Harness()

    def leaking_loader(conversation_id):
        task_id = f"{conversation_id}-q1"
        online = OnlineTask(
            task_id,
            conversation_id,
            "question",
            None,
            ({"answer": "forbidden"},),
        )
        return [online]

    manifest = tmp_path / "dev.json"
    _manifest(manifest)
    runner = LocomoControlRunner(
        manifest_path=manifest,
        output_root=tmp_path / "runs",
        question_loader=leaking_loader,
        eval_label_loader=harness.eval_label,
        runtime_factory=harness.factory,
        question_order={"conv-26": ("conv-26-q1",), "conv-30": ()},
        prompt_versions={"reader": "v1"},
        experiment_config={"candidate_k": 2},
    )

    with pytest.raises(ValueError, match="forbidden online field"):
        runner.run("E4", "conv-26")
    assert harness.factory_calls == 0


def test_method_conversation_sidecars_are_isolated_and_feed_next_question(tmp_path):
    harness = Harness()
    runner = _runner(tmp_path, harness)

    runner.run("E4", "conv-26")
    assert harness.sidecar_versions_seen == [0, 1]

    harness.sidecar_versions_seen.clear()
    runner.run("E4", "conv-30")
    assert harness.sidecar_versions_seen == [0, 1]

    first = SidecarStore(tmp_path / "runs" / "E4" / "conv-26" / "sidecar")
    second = SidecarStore(tmp_path / "runs" / "E4" / "conv-30" / "sidecar")
    assert first.get("m1").version == 2
    assert second.get("m1").version == 2


@pytest.mark.parametrize(
    ("method", "expected_writes", "expected_event", "excluded_event"),
    [
        ("E0", 0, "upstream", "selector"),
        ("E1", 0, "selector", "reviewer"),
        ("E2", 2, "selector", "reviewer"),
        ("E3", 2, "reviewer", "reflection:m1"),
        ("E4", 2, "reflection:m1", "upstream"),
    ],
)
def test_e0_through_e4_apply_only_their_declared_policy(
    tmp_path, method, expected_writes, expected_event, excluded_event
):
    harness = Harness()
    runner = _runner(tmp_path / method, harness)

    rows = runner.run(method, "conv-26")
    events = [event for _, event in harness.events]

    assert [row["write_count"] for row in rows] == [expected_writes] * 2
    assert expected_event in events
    assert excluded_event not in events


def test_e5_generates_and_sanitizes_reflection_without_persisting(tmp_path):
    harness = Harness()
    runner = _runner(tmp_path, harness)

    rows = runner.run("E5", "conv-26")
    store = SidecarStore(tmp_path / "runs" / "E5" / "conv-26" / "sidecar")

    assert all(row["write_count"] == 0 for row in rows)
    assert store.get("m1").version == 0
    assert any(event[1].startswith("reflection:") for event in harness.events)

    leaking = Harness(leaking=True)
    leaking_runner = _runner(tmp_path / "leaking", leaking)
    with pytest.raises(ValueError, match="forbidden"):
        leaking_runner.run("E5", "conv-26")
    assert SidecarStore(
        tmp_path / "leaking" / "runs" / "E5" / "conv-26" / "sidecar"
    ).get("m1").version == 0

    answer_leaking = Harness(leaking="answer")
    answer_leaking_runner = _runner(tmp_path / "answer-leaking", answer_leaking)
    with pytest.raises(ValueError, match="forbidden"):
        answer_leaking_runner.run("E5", "conv-26")

    prediction_leaking = Harness(leaking="prediction")
    prediction_leaking_runner = _runner(
        tmp_path / "prediction-leaking", prediction_leaking
    )
    with pytest.raises(ValueError, match="forbidden"):
        prediction_leaking_runner.run("E5", "conv-26")


def test_e6_writes_equal_count_after_judge_and_replay_makes_no_calls(tmp_path):
    harness = Harness()
    runner = _runner(tmp_path, harness)

    rows = runner.run("E6", "conv-26")
    assert [row["write_count"] for row in rows] == [2, 2]
    assert all(
        [item["source_memory_id"] for item in row["feedback_plan"]]
        != [item["target_memory_id"] for item in row["feedback_plan"]]
        for row in rows
    )
    assert all(row["config_hash"] and row["prompt_versions"] for row in rows)
    for task_id in ("conv-26-q1", "conv-26-q2"):
        events = [event for event_task, event in harness.events if event_task == task_id]
        assert events.index("reader") < events.index("eval_label") < events.index("judge")
        assert events.index("judge") < events.index("reviewer")
        assert events.index("reviewer") < events.index("reflection:m1")

    factory_calls = harness.factory_calls
    event_count = len(harness.events)
    replay = runner.run("E6", "conv-26")
    assert [row["stage"] for row in replay] == ["complete", "complete"]
    assert harness.factory_calls == factory_calls
    assert len(harness.events) == event_count
    assert SidecarStore(
        tmp_path / "runs" / "E6" / "conv-26" / "sidecar"
    ).get("m1").version == 2
