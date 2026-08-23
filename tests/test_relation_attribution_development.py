import json

from adapters.context.longmemeval import LongMemEvalContextAdapter
from experience_control.context import ContextBuilder
from experience_control.core import CandidatePool, MemoryBundle, OnlineTask
from experiments.run_longmemeval_contextual_set import PROTOCOL as SELECTION_PROTOCOL
from experiments.run_relation_attribution_development import (
    RelationAttributionDevelopmentRunner,
    freeze_development_manifest,
)
import experiments.run_relation_attribution_development as development_module


class Model:
    def __init__(self, response):
        self.response = response

    def chat_markdown(self, messages, *, temperature):
        return self.response

    def consume_markdown_usage(self):
        return {"prompt_tokens": 20, "completion_tokens": 10, "retries": 0}


def _bundle(memory_id):
    return MemoryBundle(
        memory_id,
        memory_id,
        f"fact {memory_id}",
        None,
        ("D1",),
        (f"D1:{memory_id[-1]}",),
        (f"fact {memory_id}",),
    )


def _claim():
    return {
        "participant_memory_ids": ["M1", "M2"],
        "relation_type": "complementary",
        "context_conditions": [],
        "confidence": 0.9,
        "rationale": "both facts are required",
    }


def test_development_manifest_freezes_by_set_size_relation_and_type_not_correctness(tmp_path):
    commit = "s" * 40
    ids = [f"q{index:02d}" for index in range(60)]
    rows = []
    evaluation = {}
    for index, task_id in enumerate(ids):
        eligible = index < 20
        rows.append(
            {
                "status": "complete",
                "protocol": SELECTION_PROTOCOL,
                "git_commit": commit,
                "config_hash": "config",
                "task_id": task_id,
                "methods": {
                    "contextual_verified": {
                        "selected_memory_ids": ["M1", "M2"] if eligible else ["M1"],
                        "selection_trace": {
                            "relation_claims": [_claim()] if eligible else []
                        },
                    }
                },
            }
        )
        evaluation[task_id] = {"question_type": f"type-{index % 4}"}
    manifest = freeze_development_manifest(
        selection_commit=commit,
        selection_rows=rows,
        development_manifest={"ids": ids},
        evaluation=evaluation,
        path=tmp_path / "manifest.json",
    )
    assert 12 <= manifest["count"] <= 18
    assert manifest["selection"]["uses_task_correctness"] is False
    assert manifest["selection"]["uses_reviewer_or_intervention_results"] is False


def test_development_runner_calls_only_reviewer_and_context_preserving_replays(
    tmp_path, monkeypatch
):
    commit = "c" * 40
    source_commit = "s" * 40
    task = OnlineTask("q1", "q1", "What happened?", "2026-01-01", ())
    context = ContextBuilder(LongMemEvalContextAdapter()).build(task)
    bundles = tuple(_bundle(value) for value in ("B", "M1", "M2"))
    pool = CandidatePool("q1", bundles, 3, "fixed", source_commit)
    method = {
        "selected_memory_ids": ["B", "M1", "M2"],
        "selection_trace": {"relation_claims": [_claim()]},
        "reader": {
            "answer": "correct",
            "cited_memory_ids": ["M1", "M2"],
            "rationale": "both facts",
            "raw_response": "raw",
        },
        "judge": {"correct": True, "cache_key": "baseline-judge"},
        "metrics": {"answer_f1": 1.0},
    }
    selection_row = {
        "status": "complete",
        "protocol": SELECTION_PROTOCOL,
        "git_commit": source_commit,
        "config_hash": "selection-config",
        "task_id": "q1",
        "context_hash": context.context_hash(),
        "candidate_pool": pool.to_dict(),
        "methods": {"contextual_verified": method},
    }
    manifest = {
        "count": 1,
        "ids": ["q1"],
        "source_selection_commit": source_commit,
    }
    review = """## Member B
Label: no clear effect
Confidence: medium
Evidence sufficient: yes
Rationale: background fact
Applicable context: None
Inapplicable context: None
Usage guidance: keep as background

## Member M1
Label: helpful
Confidence: high
Evidence sufficient: yes
Rationale: first required fact
Applicable context: None
Inapplicable context: None
Usage guidance: use for this task

## Member M2
Label: helpful
Confidence: high
Evidence sufficient: yes
Rationale: second required fact
Applicable context: None
Inapplicable context: None
Usage guidance: use for this task

## Relation M1, M2
Type: complementary
Assessment: likely supported
Confidence: high
Rationale: both are required
Applicable context: None
Requested validation: combination
"""
    seen_roles = []

    def model_factory(task_id, role):
        seen_roles.append(role)
        if role == "set_reviewer":
            return Model(review)
        if role == "intervention_reader":
            return Model("Answer: wrong\nUsed experience IDs: None\nRationale: missing fact")
        if role == "intervention_judge":
            return Model("Verdict: WRONG\nRationale: does not match")
        raise AssertionError(f"unexpected role: {role}")

    monkeypatch.setattr(development_module, "git_commit", lambda require_clean=True: commit)
    runner = RelationAttributionDevelopmentRunner(
        commit=commit,
        manifest=manifest,
        selection_rows=(selection_row,),
        online_tasks={"q1": task},
        evaluation={"q1": {"answer": "correct", "answer_session_ids": [], "turn_evidence": []}},
        model_factory=model_factory,
        output_root=tmp_path / "output",
        report_path=tmp_path / "report.md",
        live_report_path=tmp_path / "live.md",
    )
    assert runner.run() == 0
    assert set(seen_roles) == {
        "set_reviewer",
        "intervention_reader",
        "intervention_judge",
    }
    assert not any("selector" in role or "rule" in role for role in seen_roles)
    results = [
        json.loads(line)
        for line in (tmp_path / "output" / "intervention_results.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    relation_variants = [
        row for row in results if row["variant"] in {"without:M1", "without:M2"}
    ]
    assert {tuple(row["active_memory_ids"]) for row in relation_variants} == {
        ("B", "M2"),
        ("B", "M1"),
    }
    summary = json.loads(
        (tmp_path / "output" / "relation_validation_summary.json").read_text(
            encoding="utf-8"
        )
    )
    assert summary["review_relation_counts"] == {"complementary": 1}
