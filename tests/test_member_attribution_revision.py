import json

from experience_control.core import CandidatePool, MemoryBundle, OnlineTask
from experiments.revise_longmemeval_member_attribution import MemberAttributionRevision
import experiments.revise_longmemeval_member_attribution as revision_module


class ReviewerModel:
    def __init__(self, response):
        self.response = response

    def chat_markdown(self, messages, *, temperature):
        return self.response

    def consume_markdown_usage(self):
        return {
            "prompt_tokens": 100,
            "completion_tokens": 50,
            "retries": 0,
        }


def _jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def test_revision_reuses_deletions_and_creates_only_reviewer_calls(tmp_path, monkeypatch):
    commit = "c" * 40
    confirmation_root = tmp_path / "confirmation"
    attribution_root = tmp_path / "attribution"
    output_root = tmp_path / "revision"
    task_ids = [f"q{index}" for index in range(12)]
    manifest = {"ids": task_ids}
    attribution_root.mkdir(parents=True)
    (attribution_root / "manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    confirmation_rows = []
    source_results = []
    interventions = []
    online_tasks = {}
    responses = {}
    for index, task_id in enumerate(task_ids):
        member_count = 3 if index < 7 else 2
        bundles = tuple(
            MemoryBundle(
                f"M{member}",
                f"Memory {member}",
                f"fact {member}",
                None,
                ("D1",),
                (f"D1:{member}",),
                (f"fact {member}",),
            )
            for member in range(member_count)
        )
        selected = [bundle.memory_id for bundle in bundles]
        pool = CandidatePool(task_id, bundles, member_count, "fixed", commit)
        context = {
            "task_id": task_id,
            "domain": "longmemeval",
            "language": "en-US",
            "temporal_anchor": "2026-01-01",
            "task_intent": "recall",
            "target_entities": ["Alice"],
            "constraints": {"time_scope": "past"},
            "environment_features": {},
            "agent_features": {},
            "context_version": "v1",
        }
        baseline = {
            "selected_memory_ids": selected,
            "reader": {
                "answer": "answer",
                "cited_memory_ids": selected,
                "rationale": "all facts were used",
                "raw_response": "raw",
                "cache_key": f"reader:{task_id}:full",
            },
            "judge": {"cache_key": f"judge:{task_id}:full"},
            "metrics": {
                "judge_correct": index % 2 == 0,
                "answer_f1": 1.0 if index % 2 == 0 else 0.2,
                "turn_evidence_recall": 1.0,
                "session_evidence_recall": 1.0,
            },
        }
        confirmation_rows.append(
            {
                "status": "complete",
                "task_id": task_id,
                "context": context,
                "candidate_pool": pool.to_dict(),
                "methods": {"set_with_context": baseline},
            }
        )
        source_results.append(
            {
                "status": "complete",
                "task_id": task_id,
                "review": {
                    "items": [
                        {
                            "memory_id": memory_id,
                            "label": "no clear effect",
                            "rationale": "legacy",
                        }
                        for memory_id in selected
                    ]
                },
            }
        )
        for memory_id in selected:
            deletion_correct = False
            deletion_f1 = 0.2
            interventions.append(
                {
                    "plan_id": f"{task_id}:delete:{memory_id}",
                    "task_id": task_id,
                    "removed_memory_id": memory_id,
                    "deletion_effect_label": "helpful",
                    "reader": {"cache_key": f"reader:{task_id}:{memory_id}"},
                    "judge": {"cache_key": f"judge:{task_id}:{memory_id}"},
                    "metrics": {
                        "judge_correct": deletion_correct,
                        "answer_f1": deletion_f1,
                        "turn_evidence_recall": 0.5,
                        "session_evidence_recall": 1.0,
                    },
                }
            )
        responses[task_id] = "\n\n".join(
            f"""## Memory {memory_id}
Label: no clear effect
Evidence sufficient: yes
Confidence: 0.8
Rationale: the trajectory does not isolate a material effect"""
            for memory_id in selected
        )
        online_tasks[task_id] = OnlineTask(
            task_id, task_id, "What happened to Alice?", "2026-01-01", ()
        )
    _jsonl(confirmation_root / "results.jsonl", confirmation_rows)
    _jsonl(attribution_root / "results.jsonl", source_results)
    _jsonl(attribution_root / "interventions.jsonl", interventions)

    seen_roles = []

    def model_factory(task_id, role):
        seen_roles.append(role)
        return ReviewerModel(responses[task_id])

    monkeypatch.setattr(revision_module, "git_commit", lambda require_clean=True: commit)
    runner = MemberAttributionRevision(
        commit=commit,
        confirmation_root=confirmation_root,
        attribution_root=attribution_root,
        online_tasks=online_tasks,
        model_factory=model_factory,
        output_root=output_root,
        report_path=tmp_path / "report.md",
    )
    assert runner.run() == 0
    assert seen_roles == ["member_reviewer_revision"] * 12
    assert len((output_root / "revised_observed_labels.jsonl").read_text(encoding="utf-8").splitlines()) == 31
    assert len((output_root / "revised_reviewer_results.jsonl").read_text(encoding="utf-8").splitlines()) == 12
    coverage = json.loads((output_root / "validation_coverage.json").read_text(encoding="utf-8"))
    assert coverage["total"] == 31
    usage = [json.loads(line) for line in (output_root / "usage.jsonl").read_text(encoding="utf-8").splitlines()]
    assert {row["role"] for row in usage} == {"member_reviewer_revision"}
