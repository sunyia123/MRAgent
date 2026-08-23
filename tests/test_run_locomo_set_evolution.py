from experience_control.core.models import MemoryBundle, OnlineTask, ReaderResult
from experience_control.feedback.set_contribution_reviewer import (
    SetContributionItem,
    SetContributionRelation,
    SetContributionReview,
)
from experiments.run_locomo_set_evolution import LocomoSetEvolutionRunner


def _bundle(index):
    return MemoryBundle(
        f"RT-D1-{index}",
        f"memory {index}",
        f"fact {index}",
        None,
        ("D1",),
        (f"D1:{index}",),
        (f"fact {index}",),
    )


def _task(task_id):
    return OnlineTask(task_id, "conv-x", f"question {task_id}", None, ())


class StubRunner(LocomoSetEvolutionRunner):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.source_calls = 0
        self.downstream_calls = []

    def _source(self, chain):
        self.source_calls += 1
        review = SetContributionReview(
            (
                SetContributionItem(
                    "RT-D1-1", "有帮助", "高", True, "used", "use for event"
                ),
                SetContributionItem(
                    "RT-D1-2",
                    "造成误导",
                    "中",
                    True,
                    "wrong state",
                    "avoid for completed event",
                ),
            ),
            (
                SetContributionRelation(
                    "RT-D1-1", "combine_with", "RT-D1-2", "joint fact"
                ),
            ),
            "raw",
            ("raw",),
        )
        return {
            "task_id": chain["source_question_id"],
            "result": {
                "judge": {"correct": True},
                "reader": {"answer": "source prediction"},
            },
            "selected_bundles": [_bundle(1).to_dict(), _bundle(2).to_dict()],
            "review": review.to_dict(),
        }

    def _answer(self, task, sidecar, *, condition):
        snapshots = {
            memory_id: sidecar.get(memory_id)
            for memory_id in ("RT-D1-1", "RT-D1-2")
        }
        self.downstream_calls.append((condition, task.task_id, snapshots))
        result = {
            "condition": condition,
            "selected_memory_ids": [],
            "metrics": {"answer_f1": 1.0, "judge_correct": True},
        }
        return result, (), ReaderResult("answer", (), "reason", "raw")


def test_source_execution_and_reviewer_are_shared_across_c2_to_c6(tmp_path):
    chain = {
        "chain_id": "conv-x:q1->q2:control-q3",
        "source_question_id": "conv-x:q1",
        "related_question_id": "conv-x:q2",
        "unrelated_question_id": "conv-x:q3",
        "downstream_order": ["related", "unrelated"],
    }
    manifest = {
        "development_conversations": ["conv-x"],
        "unseen_test_conversations": [],
        "chains": {"conv-x": [chain]},
    }
    tasks = {
        task_id: _task(task_id)
        for task_id in ("conv-x:q1", "conv-x:q2", "conv-x:q3")
    }
    evaluation = {
        task_id: {"answer": "reference", "evidence": []} for task_id in tasks
    }
    runner = StubRunner(
        split="development",
        commit="set-commit",
        transfer_manifest=manifest,
        tasks=tasks,
        evaluation=evaluation,
        output_root=tmp_path / "run",
        embedder=lambda texts: [],
        tokenizer=None,
        model_factory=lambda task_id, role: None,
        report_path=None,
    )

    assert runner.run() == 1
    assert runner.source_calls == 1
    assert len(runner.downstream_calls) == 14

    first_by_method = {}
    for method, _, snapshots in runner.downstream_calls:
        first_by_method.setdefault(method, snapshots)
    assert first_by_method["C0"]["RT-D1-1"].version == 0
    assert first_by_method["C1"]["RT-D1-1"].version == 0
    assert first_by_method["C2"]["RT-D1-1"].priority_delta == 1
    assert first_by_method["C2"]["RT-D1-2"].priority_delta == 1
    assert first_by_method["C3"]["RT-D1-2"].priority_delta == -1
    assert first_by_method["C4"]["RT-D1-1"].usage_notes == ("use for event",)
    assert first_by_method["C4"]["RT-D1-1"].relations[0].relation_type == "combine_with"
    assert first_by_method["C5"]["RT-D1-1"].version == 0

    row = runner._run_chain("conv-x", chain)
    assert len(row["applied_updates"]["C4"]) == 2
    assert len(row["applied_updates"]["C5"]) == 2
    assert runner.source_calls == 1
