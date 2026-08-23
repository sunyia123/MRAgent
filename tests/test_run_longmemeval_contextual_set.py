import json
from pathlib import Path

import pytest

import experiments.run_longmemeval_contextual_set as contextual_module
from experience_control.core.context import ContextState
from experience_control.core.models import CandidatePool, MemoryBundle, OnlineTask
from experience_control.rules import RuleMatcher
from experiments.ablation_registry import LONGMEMEVAL_CONDITIONS
from experiments.run_longmemeval_contextual_set import (
    ContextualLongMemEvalConfig,
    ContextualLongMemEvalRunner,
    build_contextual_task,
    run_cli,
)


class SequenceModel:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def chat_markdown(self, messages, *, temperature):
        self.calls.append((messages, temperature))
        return self.responses.pop(0)


def _bundle(index):
    return MemoryBundle(
        f"M{index}", f"title {index}", f"fact {index}", "2026-01-01",
        ("D1",), (f"D1:{index}",), (f"fact {index}",),
        retrieval_scores={"rrf": 1.0 / index},
    )


def _task():
    return OnlineTask("q1", "c1", "When did Alice finish?", "2026-08-23", ())


def _context():
    return ContextState(
        "q1", "longmemeval", "en-US", "2026-08-23", "temporal",
        ("Alice",), {}, {}, {}, "test-v1"
    )


SELECTION = """## Final experience set
- M1
- M2

## Sufficiency
sufficient

## Confidence
0.82

## Relation claims
- participants: M1, M2 | relation: complementary | confidence: 0.80 | conditions: task_intent eq temporal | rationale: jointly cover the task

## Matched rule IDs used
- None

## Missing information
- None

## Recommend verification
yes

## Verification reason
Multiple experiences were selected.
"""


VERIFICATION = """## Verification conclusion
revise

## Final experience set
- M1

## Removed experiences
- M2

## Added experiences
- None

## Replacements
- None

## Relation claims
- None

## Sufficiency
sufficient

## Confidence
0.90

## Missing information
- None
"""


BLIND = """## Experience M1
Score: 3
Rationale: independently sufficient

## Experience M2
Score: 1
Rationale: useful but incomplete

## Experience M3
Score: 0
Rationale: irrelevant
"""


READER = "Answer: May\nUsed experience IDs: M1\nRationale: the set supports May."


def test_formal_method_paths_reuse_one_contextual_selection(tmp_path, monkeypatch):
    matcher_limits = []

    def build_matcher(*, max_matches):
        matcher_limits.append(max_matches)
        return RuleMatcher(max_matches=max_matches)

    monkeypatch.setattr(contextual_module, "RuleMatcher", build_matcher)
    models = {
        "contextual_selector": SequenceModel([SELECTION]),
        "contextual_verifier": SequenceModel([VERIFICATION]),
        "relation_blind_verifier": SequenceModel([BLIND]),
        "relation_blind_batch": SequenceModel([BLIND]),
        "reader": SequenceModel(
            [
                "Answer: May\nUsed experience IDs: None\nRationale: no history was selected.",
                "Answer: May\nUsed experience IDs: M1, M2, M3\nRationale: the retrieved set supports May.",
                "Answer: May\nUsed experience IDs: M3\nRationale: the baseline selected M3.",
                READER,
                "Answer: May\nUsed experience IDs: M1, M2\nRationale: the set supports May.",
            ]
        ),
    }

    def model_factory(task_id, role):
        return models[role]

    task = _task()
    config = ContextualLongMemEvalConfig(candidate_k=3, max_matched_rules=3)
    runner = ContextualLongMemEvalRunner(
        manifest={"ids": ["q1"], "split": "development"},
        commit="a" * 40,
        output_root=tmp_path / "run",
        online_tasks=(task,),
        evaluation_loader=lambda task_id: pytest.fail("evaluation leaked online"),
        embedder=lambda texts: pytest.fail("embedding should not run in this unit test"),
        tokenizer=object(),
        model_factory=model_factory,
        config=config,
        mragent_baseline_loader=lambda task_id: (_bundle(3),),
        report_path=None,
    )
    pool = CandidatePool(
        "q1", (_bundle(1), _bundle(2), _bundle(3)), 3, "rrf", "commit"
    )
    runner._contexts["q1"] = _context()
    runner._ranked_candidates["q1"] = pool.candidates
    methods, trace = runner._run_online_methods(
        task, pool, build_contextual_task(task, config)
    )

    assert set(methods) == {
        "no_history",
        "hybrid_top4",
        "mragent",
        "relation_blind_batch",
        "contextual_set",
        "contextual_verified",
        "equal_call_relation_blind",
    }
    assert len(models["contextual_selector"].calls) == 1
    assert matcher_limits == [3]
    assert len(models["contextual_verifier"].calls) == 1
    assert len(models["relation_blind_verifier"].calls) == 1
    assert trace["l5"].trigger_reasons == trace["l6"].trigger_reasons
    assert methods["contextual_set"]["selected_memory_ids"] == ["M1", "M2"]
    assert methods["contextual_verified"]["selected_memory_ids"] == ["M1"]
    assert methods["equal_call_relation_blind"]["selected_memory_ids"] == ["M1"]
    assert len(models["reader"].calls) == 5
    assert methods["contextual_set"]["display_name"] == "任务—环境条件化集合选择"


def test_main_test_entry_requires_explicit_authorization_before_loading_data(tmp_path):
    with pytest.raises(RuntimeError, match="explicit"):
        run_cli(
            "main_test",
            mragent_baseline_path=tmp_path / "missing.json",
            allow_main_test=False,
        )


def test_contextual_resume_rejects_a_result_from_another_commit(tmp_path):
    runner = object.__new__(ContextualLongMemEvalRunner)
    runner.output_root = tmp_path
    runner.config_hash = "config"
    runner.commit = "a" * 40
    runner.online_tasks = ()
    (tmp_path / "results.jsonl").write_text(
        json.dumps(
            {
                "status": "complete",
                "protocol": contextual_module.PROTOCOL,
                "task_id": "q1",
                "git_commit": "b" * 40,
                "config_hash": "config",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="mixes protocols, commits"):
        runner.run()


def test_formal_report_registry_uses_natural_language_names():
    names = [condition.display_name for condition in LONGMEMEVAL_CONDITIONS]
    assert names == [
        "无历史经验回答",
        "混合检索前四项经验",
        "原始 MRAgent 系统",
        "关系盲批量评分后选择",
        "任务—环境条件化集合选择",
        "增加关系感知集合验证",
        "相同调用次数但不分析关系",
        "官方证据经验集",
    ]
    assert not any(name.startswith("L") for name in names)


def test_new_formal_runner_does_not_reference_legacy_online_selectors():
    source = Path(__file__).parents[1].joinpath(
        "experiments", "run_longmemeval_contextual_set.py"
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


def test_development_completion_writes_live_report_but_not_formal_report(
    tmp_path, monkeypatch
):
    calls = []
    cost_calls = []
    monkeypatch.setattr(
        "experiments.run_longmemeval_contextual_set.write_longmemeval_contextual_report",
        lambda **kwargs: calls.append(kwargs["report_path"]),
    )
    monkeypatch.setattr(
        "experiments.run_longmemeval_contextual_set.write_live_api_cost_report",
        lambda commit: cost_calls.append(commit),
    )
    runner = ContextualLongMemEvalRunner(
        manifest={"ids": ["q1"], "split": "development"},
        commit="a" * 40,
        output_root=tmp_path / "run",
        online_tasks=(_task(),),
        evaluation_loader=lambda task_id: {},
        embedder=lambda texts: (),
        tokenizer=object(),
        model_factory=lambda task_id, role: None,
        config=ContextualLongMemEvalConfig(candidate_k=3),
        mragent_baseline_loader=lambda task_id: (),
        report_path=None,
    )
    runner.output_root.mkdir(parents=True, exist_ok=True)
    (runner.output_root / "results.jsonl").write_text("{}\n", encoding="utf-8")

    runner._write_reports()

    assert len(calls) == 1
    assert calls[0].name == "LongMemEval_开发集进度.md"
    assert cost_calls == ["a" * 40]
