import json

from experience_control.feedback.member_contribution_reviewer import (
    MemberContributionReviewer,
    parse_member_contribution_review,
)
from experiments.run_longmemeval_context_confirmation import (
    CHAT_CALL_LIMIT,
    load_confirmation_manifest,
)
from experiments.run_longmemeval_member_attribution import (
    MemberAttributionRunner,
    STRATA,
    deletion_effect_label,
    freeze_attribution_manifest,
    register_equivalent_attribution_rows,
    register_equivalent_incomplete_state,
)
import experiments.run_longmemeval_member_attribution as attribution_module
from experiments.run_longmemeval_context_mvp import build_task_brief
from experience_control.core.models import MemoryBundle, OnlineTask, ReaderResult


def _task(task_id="q1"):
    return OnlineTask(task_id, "c", "What happened to Alice?", "2026-08-23", ())


def _bundle(memory_id):
    return MemoryBundle(memory_id, memory_id, "fact", "2026-01-01", ("s",), ("t",), ("fact",))


def test_confirmation_manifest_is_exact_dev60_minus_prompt_development_12():
    manifest = load_confirmation_manifest()
    assert manifest["count"] == len(manifest["ids"]) == 48
    assert CHAT_CALL_LIMIT == 430
    assert len(set(manifest["ids"])) == 48


def test_attribution_freeze_uses_order_type_and_set_size_not_correctness(tmp_path):
    ids = [f"q{index:02d}" for index in range(12)]
    confirmation = {"ids": ids}
    rows = {
        task_id: {
            "methods": {
                "set_with_context": {"selected_memory_ids": ["M1", "M2"]}
            }
        }
        for task_id in ids
    }
    evaluation = {
        task_id: {"question_type": STRATA[index // 4]}
        for index, task_id in enumerate(ids)
    }
    manifest = freeze_attribution_manifest(
        tmp_path,
        confirmation,
        rows,
        evaluation,
        commit="a" * 40,
    )
    assert manifest["ids"] == ids
    assert manifest["selection"]["uses_task_correctness"] is False
    assert manifest["selection"]["uses_review_or_deletion_results"] is False
    assert json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8")) == manifest


def test_member_reviewer_has_only_member_labels_without_rules_or_relations():
    bundles = (_bundle("M1"), _bundle("M2"))
    messages = MemberContributionReviewer.render_messages(
        build_task_brief(_task()),
        bundles,
        ReaderResult("answer", ("M1",), "because", "raw"),
        result_correct=True,
    )
    prompt = "\n".join(message["content"] for message in messages)
    assert "helpful" in prompt and "no clear effect" in prompt and "misleading" in prompt
    assert "Do not" in prompt
    assert "propose usage rules" in prompt
    response = """## Memory M1
Label: helpful
Evidence sufficient: yes
Confidence: 0.9
Rationale: supplied the cited fact

## Memory M2
Label: no clear effect
Evidence sufficient: no
Confidence: 0.4
Rationale: was not used in the Reader trajectory
"""
    items = parse_member_contribution_review(response, ("M1", "M2"))
    assert [item.label for item in items] == ["helpful", "no clear effect"]
    assert [item.evidence_sufficient for item in items] == [True, False]


def test_deletion_effect_labels_use_judge_then_f1_change():
    assert deletion_effect_label(
        baseline_correct=True,
        baseline_f1=1.0,
        deletion_correct=False,
        deletion_f1=0.0,
    ) == "helpful"
    assert deletion_effect_label(
        baseline_correct=False,
        baseline_f1=0.0,
        deletion_correct=True,
        deletion_f1=1.0,
    ) == "misleading"
    assert deletion_effect_label(
        baseline_correct=False,
        baseline_f1=0.2,
        deletion_correct=False,
        deletion_f1=0.2,
    ) == "no clear effect"


class SequenceModel:
    def __init__(self, responses):
        self.responses = list(responses)

    def chat_markdown(self, messages, *, temperature):
        return self.responses.pop(0)

    def consume_markdown_usage(self):
        return {"prompt_tokens": 10, "completion_tokens": 5, "retries": 0}


def test_member_attribution_runs_one_review_and_each_deletion_offline(
    tmp_path, monkeypatch
):
    commit = "a" * 40
    ids = [f"q{index:02d}" for index in range(12)]
    tasks = {
        task_id: OnlineTask(
            task_id,
            "c",
            f"What happened in {task_id}?",
            "2026-08-23",
            (),
        )
        for task_id in ids
    }
    pool = {
        "task_id": "placeholder",
        "candidate_k": 2,
        "retrieval_policy": "test",
        "source_commit": commit,
        "candidates": [_bundle("M1").to_dict(), _bundle("M2").to_dict()],
    }
    confirmation_rows = {}
    evaluation = {}
    for index, task_id in enumerate(ids):
        task_pool = {**pool, "task_id": task_id}
        confirmation_rows[task_id] = {
            "candidate_pool": task_pool,
            "methods": {
                "set_with_context": {
                    "selected_memory_ids": ["M1", "M2"],
                    "reader": {
                        "answer": "answer",
                        "cited_memory_ids": ["M1"],
                        "rationale": "test",
                        "raw_response": "raw",
                    },
                    "metrics": {"judge_correct": True, "answer_f1": 1.0},
                }
            },
        }
        evaluation[task_id] = {
            "answer": "answer",
            "answer_session_ids": [],
            "turn_evidence": [],
            "question_type": STRATA[index // 4],
        }
    manifest = {
        "ids": ids,
        "tasks": [
            {
                "task_id": task_id,
                "question_type": STRATA[index // 4],
                "selected_memory_ids": ["M1", "M2"],
            }
            for index, task_id in enumerate(ids)
        ],
    }
    review_response = """## Memory M1
Label: no clear effect
Evidence sufficient: no
Confidence: 0.5
Rationale: no demonstrated effect

## Memory M2
Label: no clear effect
Evidence sufficient: no
Confidence: 0.5
Rationale: no demonstrated effect
"""
    models = {
        "member_reviewer": SequenceModel([review_response] * 12),
        "intervention_reader": SequenceModel(
            [
                "Answer: answer\nUsed experience IDs: None\nRationale: test"
                for _ in range(24)
            ]
        ),
        "intervention_judge": SequenceModel(
            ["Verdict: CORRECT\nRationale: matches" for _ in range(24)]
        ),
    }
    monkeypatch.setattr(attribution_module, "git_commit", lambda **kwargs: commit)
    monkeypatch.setattr(attribution_module, "LIVE_REPORT_PATH", tmp_path / "live.md")
    monkeypatch.setattr(attribution_module, "REPORT_PATH", tmp_path / "final.md")
    runner = MemberAttributionRunner(
        commit=commit,
        confirmation_root=tmp_path / "confirmation",
        manifest=manifest,
        confirmation_rows=confirmation_rows,
        online_tasks=tasks,
        evaluation=evaluation,
        model_factory=lambda task_id, role: models[role],
    )
    assert runner.run() == 12
    assert len((runner.output_root / "results.jsonl").read_text(encoding="utf-8").splitlines()) == 12
    assert len((runner.output_root / "interventions.jsonl").read_text(encoding="utf-8").splitlines()) == 24
    assert "100.00%" in (tmp_path / "final.md").read_text(encoding="utf-8")


def test_repair_reregisters_only_complete_source_tasks(tmp_path):
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    complete = {
        "task_id": "q1",
        "status": "complete",
        "review": {},
        "interventions": [],
    }
    incomplete_review = {"task_id": "q2", "review": {}}
    for name, rows in {
        "results.jsonl": [complete],
        "reviews.jsonl": [{"task_id": "q1", "review": {}}, incomplete_review],
        "interventions.jsonl": [
            {"task_id": "q1", "plan_id": "q1:d1"},
            {"task_id": "q2", "plan_id": "q2:d1"},
        ],
    }.items():
        (source / name).write_text(
            "\n".join(json.dumps(row) for row in rows) + "\n",
            encoding="utf-8",
        )
    register_equivalent_attribution_rows(
        source,
        target,
        source_commit="a" * 40,
        repair_commit="b" * 40,
    )
    copied_results = [
        json.loads(line)
        for line in (target / "results.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    copied_reviews = [
        json.loads(line)
        for line in (target / "reviews.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [row["task_id"] for row in copied_results] == ["q1"]
    assert [row["task_id"] for row in copied_reviews] == ["q1"]
    assert copied_results[0]["cache_replay"] is True
    assert copied_results[0]["equivalence_verified"] is True


def test_repair_can_reregister_completed_state_from_incomplete_task(tmp_path):
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    (source / "reviews.jsonl").write_text(
        json.dumps({"task_id": "q2", "review": {}}) + "\n",
        encoding="utf-8",
    )
    (source / "interventions.jsonl").write_text(
        json.dumps({"task_id": "q2", "plan_id": "q2:d1"}) + "\n",
        encoding="utf-8",
    )
    register_equivalent_incomplete_state(
        source,
        target,
        source_commit="a" * 40,
        repair_commit="b" * 40,
    )
    review = json.loads(
        (target / "reviews.jsonl").read_text(encoding="utf-8").strip()
    )
    intervention = json.loads(
        (target / "interventions.jsonl").read_text(encoding="utf-8").strip()
    )
    assert review["task_id"] == intervention["task_id"] == "q2"
    assert review["equivalence_verified"] is True
    assert intervention["cache_replay"] is True
