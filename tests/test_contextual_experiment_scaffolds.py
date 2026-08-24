import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

import experiments.run_relation_attribution as attribution_module
from experience_control.core.context import ContextState
from experience_control.core.models import CandidatePool, MemoryBundle, OnlineTask, ReaderResult
from experience_control.core.usage_rules import (
    ConditionalUsageRule,
    MemberAttribution,
    RelationClaim,
    RuleCondition,
    RuleParticipant,
    SetContributionReview,
    ValidationEvidence,
)
from experience_control.rules import RuleConsolidator, UsageRuleStore
from experience_control.evaluation.judge_runner import JudgeResult
from experience_control.reader.content_cache import CachedReaderResult
from experiments.ablation_registry import MECHANISM_ABLATIONS
from experiments.build_locomo_conditional_transfer_manifest import conversation_chains
from experiments.run_locomo_conditional_rules import (
    LoCoMoConditionalConfig,
    LoCoMoConditionalRuleRunner,
    build_rule_branches,
    run_cli as run_locomo,
)
from experiments.run_relation_attribution import (
    AttributionConfig,
    RelationAttributionRunner,
    _select_mechanism_with_token_budget_projection,
    load_formal_task_artifacts,
    run_cli as run_attribution,
)
from experiments.run_longmemeval_contextual_set import _bundle_tokens
from experience_control.selection.contextual_set_selector import ContextualSetSelector
from experiments.scientific_common import ROOT, relation_attribution_output_root


def _rule(action="combine"):
    return ConditionalUsageRule(
        "r1",
        (RuleParticipant("M1"), RuleParticipant("M2")),
        action,
        (RuleCondition("task_intent", "eq", "factual_recall"),),
        ("locomo",),
        0.8,
        0,
        0,
        "tentative",
        None,
        None,
        ("source",),
        (),
        1,
    )


def _review():
    members = (
        MemberAttribution(
            "M1", "helpful", "high", True, "used", (), (), "use for facts"
        ),
        MemberAttribution(
            "M2", "misleading", "medium", True, "wrong phase", (), (), "avoid in future"
        ),
    )
    return SetContributionReview(members, (), (_rule(),), "")


def test_locomo_manifest_requires_shared_evidence_with_matched_and_mismatched_contexts():
    record = {
        "sample_id": "conv-x",
        "qa": [
            {"question": "What did Alice buy?", "answer": "a bike", "evidence": ["d1"], "category": 1},
            {"question": "Where did Alice use the bike?", "answer": "at home", "evidence": ["d1", "d2"], "category": 1},
            {"question": "What will Alice do with the bike?", "answer": "sell it", "evidence": ["d1", "d3"], "category": 2},
            {"question": "Where did Bob travel?", "answer": "Paris", "evidence": ["d9"], "category": 1},
        ],
    }
    chains = conversation_chains(record)
    assert len(chains) == 1
    chain = chains[0]
    assert chain["matched_shared_evidence_turn_ids"] == ["d1"]
    assert chain["mismatched_shared_evidence_turn_ids"] == ["d1"]
    assert chain["source_context"] == chain["matched_context"]
    assert chain["source_context"] != chain["mismatched_context"]
    assert set(chain["source_evidence_turn_ids"]).isdisjoint(
        chain["unrelated_evidence_turn_ids"]
    )


def test_frozen_locomo_manifest_has_result_blind_mechanism_subset():
    manifest = json.loads(
        Path(__file__).parents[1]
        .joinpath("manifests", "locomo_conditional_transfer_chains.json")
        .read_text(encoding="utf-8")
    )
    selected = manifest["mechanism_subset"]["chain_ids"]
    assert len(selected) == 12
    assert selected[:2] == [
        chain["chain_id"] for chain in manifest["chains"]["conv-26"][:2]
    ]
    assert "fixed before method results" in manifest["mechanism_subset"]["selection_rule"]


def test_locomo_branches_share_one_rule_proposal_and_only_change_local_use_policy():
    validated = replace(_rule(), status="validated", support_count=1)
    branches = {branch.condition_id: branch for branch in build_rule_branches(
        _review(), (_rule(),), (validated,), ("M1", "M2"), source_correct=True
    )}
    assert set(branches) == {
        "no_writeback", "shared_feedback", "numeric_priority",
        "unconditional_rules", "tentative_rules", "validated_rules",
        "validated_expansion", "shuffled_bindings",
    }
    assert branches["shared_feedback"].numeric_priorities == {"M1": 1, "M2": 1}
    assert branches["numeric_priority"].numeric_priorities == {"M1": 1, "M2": -1}
    assert branches["unconditional_rules"].persisted_rules[0].conditions == ()
    assert branches["tentative_rules"].persisted_rules == (_rule(),)
    assert branches["tentative_rules"].features.allow_relation_expansion is False
    assert branches["validated_rules"].persisted_rules == (validated,)
    assert branches["validated_expansion"].features.allow_relation_expansion is True
    assert branches["shuffled_bindings"].persisted_rules[0].signature() != _rule().signature()


def test_combine_rule_cannot_be_validated_by_a_deletion_intervention(tmp_path):
    consolidator = RuleConsolidator(UsageRuleStore(tmp_path / "rules"))
    evidence = ValidationEvidence(
        "v1", "deletion", "q1", ("M1", "M2"), "context", "supported",
        {"judge_delta": 1.0}, ("reader",), ("judge",)
    )
    result = consolidator.consolidate((_rule(),), task_id="q1", evidence=(evidence,))
    assert result.written_rules[0].status == "tentative"
    assert result.validation_ids == ()


def test_future_expensive_entries_are_explicitly_closed_by_default(tmp_path):
    with pytest.raises(RuntimeError, match="allow-main-test"):
        run_locomo("main_test", allow_main_test=False)
    with pytest.raises(RuntimeError, match="allow-attribution"):
        run_attribution(allow_attribution=False)


def test_attribution_usage_roles_map_to_distinct_paper_evidence():
    assert attribution_module._call_evidence("mechanism_without_time_selector") == (
        "任务环境、时间、关系与最小集机制消融"
    )
    assert attribution_module._call_evidence("mechanism_judge") == (
        "机制消融语义正确性评价"
    )
    assert attribution_module._call_evidence("intervention_judge") == (
        "受控重放结果依赖判定"
    )
    assert AttributionConfig().token_counter_version


def test_attribution_reviews_only_relations_inside_the_final_set():
    valid = RelationClaim(("M1", "M2"), "complementary", (), 0.8, "both needed")
    removed_member = RelationClaim(
        ("M1", "M3"), "redundant", (), 0.7, "M3 was removed"
    )

    assert attribution_module._selected_relation_claims(
        (valid, removed_member),
        ("M1", "M2"),
    ) == (valid,)


def test_mechanism_selector_projects_only_all_token_budget_failures():
    first = MemoryBundle(
        "M1", "first", "fact one", "2026-01-01", ("D1",), ("D1:1",),
        ("fact one",), retrieval_scores={"rrf": 1.0}
    )
    second = MemoryBundle(
        "M2", "second", "fact two", "2026-01-02", ("D2",), ("D2:1",),
        ("fact two",), retrieval_scores={"rrf": 0.9}
    )
    pool = CandidatePool("q1", (first, second), 2, "rrf", "commit")
    task = OnlineTask("q1", "c1", "What happened?", "2026-08-23", ())
    context = ContextState(
        "q1", "longmemeval", "en-US", "2026-08-23", "factual_recall",
        (), {}, {}, {}, "test-v1"
    )
    response = """## Final experience set
- M1
- M2

## Sufficiency
sufficient

## Confidence
0.9

## Unique contribution of each selected experience
- M1: supplies the first fact
- M2: supplies the second fact

## Relation claims
- None

## Matched rule IDs used
- None

## Missing information
- None

## Recommend verification
no

## Verification reason
None
"""

    class RepeatingModel:
        def __init__(self):
            self.calls = 0

        def chat_markdown(self, messages, *, temperature):
            self.calls += 1
            return response

    model = RepeatingModel()
    selector = ContextualSetSelector(model)
    budget = _bundle_tokens((first,), "en-US")
    selection = _select_mechanism_with_token_budget_projection(
        selector,
        task,
        context,
        pool,
        (),
        max_selected_memories=4,
        max_selected_tokens=budget,
        max_relation_claims=4,
        require_minimal_set=True,
    )

    assert selection.result.selected_memory_ids == ("M1",)
    assert selection.result.sufficiency == "uncertain"
    assert selection.result.unique_contributions == (
        ("M1", "supplies the first fact"),
    )
    assert selection.verification_reasons == ("token_budget_projection",)
    assert selection.model_call_count == model.calls == 3
    assert str(budget) in selection.contract.user_prompt


def test_attribution_models_share_balance_aware_key_router(monkeypatch):
    class Router:
        current_key = "key-1"

    class LLM:
        def __init__(self, *, api_key):
            self.api_key = api_key

    router = Router()
    monkeypatch.setattr(attribution_module, "_configure_siliconflow", lambda: router)
    monkeypatch.setattr("llm.controller.LLM", LLM)

    factory = attribution_module._real_model_factory()
    first = factory("task-1", "set_reviewer")
    second = factory("task-1", "intervention_reader")

    assert first.router is router
    assert second.router is router
    assert first.model.llm.api_key == "key-1"
    assert second.model.llm.api_key == "key-1"


def test_new_locomo_formal_path_has_no_legacy_online_selector_classes():
    source = Path(__file__).parents[1].joinpath(
        "experiments", "run_locomo_conditional_rules.py"
    ).read_text(encoding="utf-8")
    for legacy in (
        "PointwiseSelector",
        "SetConditionedSelector",
        "SelectionController",
        "TaskBriefUpdater",
        "PairResolver",
        "ReflectionWriter",
    ):
        assert legacy not in source


def test_locomo_runner_does_not_load_evaluation_labels_during_construction(tmp_path):
    tasks = {
        task_id: OnlineTask(task_id, "conv-26", "question", None, ())
        for task_id in ("source", "matched", "mismatched", "unrelated")
    }
    manifest = {
        "development_conversations": ["conv-26"],
        "unseen_test_conversations": [],
        "mechanism_subset": {"chain_ids": ["chain-1"]},
        "chains": {
            "conv-26": [
                {
                    "chain_id": "chain-1",
                    "source_question_id": "source",
                    "matched_question_id": "matched",
                    "mismatched_question_id": "mismatched",
                    "unrelated_question_id": "unrelated",
                    "source_evidence_turn_ids": ["D1:1"],
                    "answer_hashes": {"source": "hidden"},
                }
            ]
        },
    }

    runner = LoCoMoConditionalRuleRunner(
        split="development",
        commit="a" * 40,
        transfer_manifest=manifest,
        tasks=tasks,
        evaluation_loader=lambda task_id: pytest.fail("evaluation loaded online"),
        output_root=tmp_path / "run",
        embedder=lambda texts: (),
        tokenizer=object(),
        model_factory=lambda task_id, role: None,
    )
    online_chain = runner.manifest["chains"]["conv-26"][0]
    assert "source_evidence_turn_ids" not in online_chain
    assert "answer_hashes" not in online_chain


def test_relation_attribution_uses_the_specified_independent_run_root():
    commit = "a" * 40
    assert relation_attribution_output_root(commit) == (
        ROOT / "runs" / "scientific" / "relation_attribution" / commit / "test120"
    )


def test_attribution_loads_reference_answer_only_after_online_readers(
    monkeypatch,
):
    events = []
    bundle = MemoryBundle(
        "M1", "title", "fact", "2026-01-01", ("D1",), ("D1:1",),
        ("fact",), retrieval_scores={"rrf": 1.0}
    )
    pool = CandidatePool("q1", (bundle,), 1, "rrf", "commit")
    task = OnlineTask("q1", "c1", "When did Alice finish?", "2026-08-23", ())
    context = ContextState(
        "q1", "longmemeval", "en-US", "2026-08-23", "temporal",
        ("Alice",), {}, {}, {}, "test-v1"
    )

    class FakeSelector:
        def __init__(self, *args, **kwargs):
            pass

        def select(self, *args, **kwargs):
            events.append("selector")
            return SimpleNamespace(
                selected_bundles=(bundle,),
                result=SimpleNamespace(selected_memory_ids=("M1",)),
                to_dict=lambda: {},
                contract=None,
            )

    class FakeReader:
        def answer(self, *args, **kwargs):
            events.append("reader")
            return CachedReaderResult(
                ReaderResult("May", ("M1",), "supported", "raw"),
                "reader-key",
                False,
            )

    class FakeJudge:
        def evaluate_offline(self, **kwargs):
            events.append("judge")
            return JudgeResult("q1", True, "correct", "raw")

    def load_evaluation(task_id):
        assert task_id == "q1"
        assert events == ["selector", "reader"]
        events.append("evaluation")
        return {"answer": "May"}

    monkeypatch.setattr(attribution_module, "ContextualSetSelector", FakeSelector)
    monkeypatch.setattr(
        attribution_module, "MECHANISM_ABLATIONS", (MECHANISM_ABLATIONS[0],)
    )
    runner = object.__new__(RelationAttributionRunner)
    runner.config = AttributionConfig()
    runner.evaluation_loader = load_evaluation
    runner._model = lambda *args, **kwargs: None
    runner._reader = lambda *args, **kwargs: FakeReader()
    runner._judge = lambda *args, **kwargs: FakeJudge()

    results, label = runner._run_mechanism_ablations(task, context, pool, {})

    assert label == {"answer": "May"}
    assert events == ["selector", "reader", "evaluation", "judge"]
    assert results["without_context"]["judge"]["correct"] is True


def test_attribution_requires_and_copies_the_formal_task_artifact_contract(
    tmp_path,
):
    task_root = tmp_path / "formal-task"
    for source in attribution_module._FORMAL_REQUIRED_ARTIFACTS:
        path = task_root / source
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "prompt" if path.suffix == ".md" else "{}",
            encoding="utf-8",
        )

    artifacts = load_formal_task_artifacts(task_root)

    assert set(artifacts) == set(
        attribution_module._FORMAL_REQUIRED_ARTIFACTS.values()
    )
    assert artifacts["selector_prompt.md"] == "prompt"
    assert artifacts["selection_result.json"] == {}

    verifier = task_root / "methods/contextual_verified/verifier_prompt.md"
    verifier.write_text("prompt", encoding="utf-8")
    with pytest.raises(FileNotFoundError, match="must exist together"):
        load_formal_task_artifacts(task_root)


def test_relation_attribution_stops_after_two_identical_system_failures(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(attribution_module, "record_change", lambda *args, **kwargs: None)
    runner = object.__new__(RelationAttributionRunner)
    runner.output_root = tmp_path / "attribution"
    runner.config_hash = "config"
    runner.commit = "a" * 40
    runner.audit_manifest = {"ids": ["q1", "q2", "q3"]}
    calls = []

    def fail(task_id):
        calls.append(task_id)
        raise RuntimeError("endpoint unavailable")

    runner._run_task = fail
    with pytest.raises(RuntimeError, match="isolated failures"):
        runner.run()

    assert calls == ["q1", "q2"]
    status = json.loads(
        (tmp_path / "attribution" / "tasks" / "q2" / "status.json").read_text(
            encoding="utf-8"
        )
    )
    progress = json.loads(
        (tmp_path / "attribution" / "progress.json").read_text(encoding="utf-8")
    )
    assert status["status"] == "incomplete"
    assert progress["status"] == "incomplete_failures_require_repair"
    assert progress["last_successful_task"] is None


def test_locomo_stops_after_two_identical_system_failures(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "experiments.run_locomo_conditional_rules.record_change",
        lambda *args, **kwargs: None,
    )
    runner = object.__new__(LoCoMoConditionalRuleRunner)
    runner.output_root = tmp_path / "locomo"
    runner.config_hash = "config"
    runner.commit = "a" * 40
    runner.split = "development"
    runner.conversations = ("conv-26",)
    runner.manifest = {
        "chains": {
            "conv-26": [
                {"chain_id": "c1"},
                {"chain_id": "c2"},
                {"chain_id": "c3"},
            ]
        }
    }
    calls = []

    def fail(conversation, chain):
        calls.append((conversation, chain["chain_id"]))
        raise RuntimeError("endpoint unavailable")

    runner._run_chain = fail
    with pytest.raises(RuntimeError, match="isolated failures"):
        runner.run()

    assert calls == [("conv-26", "c1"), ("conv-26", "c2")]
    status = json.loads(
        (tmp_path / "locomo" / "tasks" / "c2" / "status.json").read_text(
            encoding="utf-8"
        )
    )
    progress = json.loads(
        (tmp_path / "locomo" / "progress.json").read_text(encoding="utf-8")
    )
    assert status["status"] == "incomplete"
    assert progress["status"] == "incomplete_failures_require_repair"
    assert progress["last_successful_task"] is None


def test_locomo_sparse_rule_validation_preserves_background_and_roles():
    runner = object.__new__(LoCoMoConditionalRuleRunner)
    runner.config = LoCoMoConditionalConfig()
    runner.evaluation_loader = lambda task_id: {
        "answer": "correct",
        "evidence": ["M1", "M2"],
    }
    roles = []

    class FakeReader:
        def answer(self, brief, bundles, *, context):
            return CachedReaderResult(
                ReaderResult("wrong", (), "intervention", "reader raw"),
                "reader-key-" + "+".join(bundle.memory_id for bundle in bundles),
                False,
            )

    class FakeJudge:
        def evaluate_offline(self, **kwargs):
            return JudgeResult(
                kwargs["task_id"], False, "wrong", "judge raw", False, "judge-key"
            )

    def reader(task_id, *, role="reader"):
        roles.append(role)
        return FakeReader()

    def judge(task_id, *, role="judge"):
        roles.append(role)
        return FakeJudge()

    runner._reader = reader
    runner._judge = judge
    task = OnlineTask("q", "conv-26", "question", None, ())
    context = ContextState("q", "locomo", "en-US", None, "recall", (), {}, {}, {}, "v1")
    bundles = tuple(
        MemoryBundle(value, value, value, None, ("D1",), (value,), (value,))
        for value in ("B", "M1", "M2")
    )
    pool = CandidatePool("q", bundles, 3, "frozen", "commit")
    claim = RelationClaim(
        ("M1", "M2"), "complementary", (), 0.9, "jointly necessary"
    )
    online = {
        "context": context,
        "candidate_pool": pool,
        "selection": SimpleNamespace(
            final_bundles=bundles,
            verification=SimpleNamespace(
                result=SimpleNamespace(relation_claims=(claim,))
            ),
        ),
    }
    rule = _rule()

    plan, evidence, rows = runner._validate_source_rule(
        task=task,
        online=online,
        source_result={
            "judge": {"correct": True},
            "metrics": {"answer_f1": 1.0, "evidence_recall": 1.0},
        },
        proposed_rules=(rule,),
    )

    assert plan is not None and plan["priority"] == 1
    assert [row["active_memory_ids"] for row in rows] == [
        ["B", "M2"],
        ["B", "M1"],
    ]
    assert evidence[0].verdict == "supported"
    assert roles == [
        "rule_validation_reader", "rule_validation_judge",
        "rule_validation_reader", "rule_validation_judge",
    ]
