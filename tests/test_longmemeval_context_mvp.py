import json
import sys

import pytest

from adapters.context.longmemeval import LongMemEvalContextAdapter
from experience_control.context import ContextBuilder
from experience_control.core.context import ContextState
from experience_control.core.models import CandidatePool, MemoryBundle, OnlineTask, TaskBrief
from experience_control.reader import ContentCachedReader, FixedReader
from experience_control.reporting.context_mvp import render_context_mvp_report
from experience_control.evaluation import UsageRecord, UsageRecorder
from experience_control.selection.common import MarkdownParseError
from experience_control.selection.context_mvp_selector import (
    ContextMvpSetSelector,
    parse_context_mvp_selection,
    render_context_mvp_prompt,
)
from experience_control.selection.token_counter import fixed_token_count
from experience_control.context import render_context
from experiments.run_longmemeval_context_mvp import (
    METHODS,
    WITH_CONTEXT_FEATURES,
    WITHOUT_CONTEXT_FEATURES,
    ChatBudget,
    ChatCallLimitReached,
    ContextMvpConfig,
    ContextMvpRunner,
    load_context_mvp_manifest,
)
import experiments.run_longmemeval_context_mvp as context_mvp_module


class SequenceModel:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def chat_markdown(self, messages, *, temperature):
        self.calls.append((messages, temperature))
        return self.responses.pop(0)

    def consume_markdown_usage(self):
        return {"prompt_tokens": 10, "completion_tokens": 5, "retries": 0}


class CharacterTokenizer:
    is_fast = True

    def __call__(self, text, *, add_special_tokens, return_offsets_mapping):
        return {
            "input_ids": list(range(len(text))),
            "offset_mapping": [(index, index + 1) for index in range(len(text))],
        }


def _task():
    return OnlineTask(
        "q1",
        "conv1",
        "When did Alice finish the project?",
        "2026-08-23",
        (
            {
                "session_index": 1,
                "session_id": "s1",
                "date": "2026-08-01",
                "turns": (
                    {"turn_id": "D1:0", "role": "user", "content": "Alice started."},
                ),
            },
        ),
    )


def _bundle(index):
    return MemoryBundle(
        f"M{index}",
        f"title {index}",
        f"fact {index}",
        "2026-08-01",
        ("D1",),
        (f"D1:{index}",),
        (f"fact {index}",),
        usage_notes=("legacy guidance must stay hidden",),
    )


def _pool(count=3):
    return CandidatePool(
        "q1", tuple(_bundle(index) for index in range(1, count + 1)), count, "rrf", "raw"
    )


def _response(ids=("M1",), *, sufficiency="sufficient"):
    selected = "\n".join(f"- {memory_id}" for memory_id in ids) or "- None"
    contributions = (
        "\n".join(
            f"- {memory_id}: supplies a distinct required fact" for memory_id in ids
        )
        or "- None"
    )
    return f"""## Selected Experience Set
{selected}

## Set Sufficiency
{sufficiency}

## Selection Confidence
0.82

## Missing Information
- None

## Unique Contribution of Each Selected Experience
{contributions}

## Selection Rationale
The selected set covers the required historical information.
"""


def _brief():
    return TaskBrief("q1", "answer", (), (), (), None, _task().question)


def test_frozen_manifest_has_four_tasks_per_required_stratum():
    manifest = load_context_mvp_manifest()
    assert manifest["count"] == 12
    assert manifest["selection"]["question_type_quotas"] == {
        "knowledge-update": 4,
        "temporal-reasoning": 4,
        "multi-session": 4,
    }


def test_context_and_no_context_features_differ_only_on_context_inputs():
    left = WITHOUT_CONTEXT_FEATURES.to_dict()
    right = WITH_CONTEXT_FEATURES.to_dict()
    assert {key for key in left if left[key] != right[key]} == {
        "use_context_state",
        "use_temporal_anchor",
    }
    assert left["use_usage_rules"] is right["use_usage_rules"] is False
    assert left["expose_relation_claims"] is right["expose_relation_claims"] is False
    assert left["use_set_verifier"] is right["use_set_verifier"] is False


def test_selector_prompts_share_candidates_and_only_one_contains_context():
    context = ContextBuilder(LongMemEvalContextAdapter()).build(
        _task(), agent_features={"model": "m", "tools": "none"}
    )
    without = render_context_mvp_prompt(
        _task(), _pool(), context=None, locale="en-US",
        max_selected_memories=4, max_selected_tokens=2048,
    )
    with_context = render_context_mvp_prompt(
        _task(), _pool(), context=context, locale="en-US",
        max_selected_memories=4, max_selected_tokens=2048,
    )
    assert "# Task–environment context" not in without.user_prompt
    assert "# Task–environment context" in with_context.user_prompt
    assert "Time scope:" in with_context.user_prompt
    assert "Locate the requested event or state in time." in with_context.user_prompt
    assert "Alice" in with_context.user_prompt
    assert "agent.model" not in with_context.user_prompt
    for memory_id in ("M1", "M2", "M3"):
        assert without.user_prompt.count(f"Candidate experience {memory_id}") == 1
        assert with_context.user_prompt.count(f"Candidate experience {memory_id}") == 1
    for forbidden in (
        "Relation Claims",
        "Matched Rule",
        "Historical usage guidance",
        "combine",
        "replace",
        "avoid",
        "usage rule",
    ):
        assert forbidden not in without.system_prompt + without.user_prompt
        assert forbidden not in with_context.system_prompt + with_context.user_prompt


@pytest.mark.parametrize("ids", [(), ("M1",), ("M1", "M2")])
def test_selector_accepts_empty_single_and_multiple_sets(ids):
    result = parse_context_mvp_selection(
        _response(ids),
        locale="en-US",
        candidates=_pool().candidates,
        max_selected_memories=4,
        max_selected_tokens=2048,
    )
    assert result.selected_memory_ids == ids
    assert result.relation_claims == ()
    assert result.matched_rule_ids == ()
    assert tuple(memory_id for memory_id, _ in result.unique_contributions) == ids


def test_selector_rejects_extra_sections_and_more_than_four_items():
    candidates = _pool(5).candidates
    with pytest.raises(MarkdownParseError, match="count budget"):
        parse_context_mvp_selection(
            _response(tuple(f"M{index}" for index in range(1, 6))),
            locale="en-US",
            candidates=candidates,
            max_selected_memories=4,
            max_selected_tokens=2048,
        )
    with pytest.raises(MarkdownParseError, match="fixed protocol"):
        parse_context_mvp_selection(
            _response(("M1",)) + "\n## Relation Claims\n- None\n",
            locale="en-US",
            candidates=candidates,
            max_selected_memories=4,
            max_selected_tokens=2048,
        )


def test_context_v2_is_concise_and_contains_only_actionable_fields():
    context = ContextBuilder(LongMemEvalContextAdapter()).build(_task())
    rendered = render_context(context)
    assert fixed_token_count(rendered) <= 150
    for required in (
        "Task intent:",
        "Entity scope:",
        "Time scope:",
        "State scope:",
        "Event status:",
        "Must satisfy:",
        "Must exclude:",
    ):
        assert required in rendered
    for forbidden in ("Domain:", "Agent features", "conversation_id", _task().question):
        assert forbidden not in rendered


def test_minimality_requires_one_unique_contribution_per_selected_memory():
    invalid = _response(("M1", "M2")).replace(
        "- M2: supplies a distinct required fact\n", ""
    )
    with pytest.raises(MarkdownParseError, match="exactly once"):
        parse_context_mvp_selection(
            invalid,
            locale="en-US",
            candidates=_pool().candidates,
            max_selected_memories=4,
            max_selected_tokens=2048,
        )


def test_both_selectors_use_one_call_and_the_same_pool_order():
    context = ContextBuilder(LongMemEvalContextAdapter()).build(_task())
    pool = _pool()
    without_model = SequenceModel([_response(("M1",))])
    with_model = SequenceModel([_response(("M2",))])
    without = ContextMvpSetSelector(without_model).select(
        _task(), pool, context=None
    )
    with_context = ContextMvpSetSelector(with_model).select(
        _task(), pool, context=context
    )
    assert without.model_call_count == with_context.model_call_count == 1
    assert [bundle.memory_id for bundle in pool.candidates] == ["M1", "M2", "M3"]
    assert "Candidate experience M1" in without.prompt.user_prompt
    assert "Candidate experience M1" in with_context.prompt.user_prompt


def test_fixed_reader_english_path_sees_only_question_and_final_set():
    messages = FixedReader.render_messages(
        _brief(), (_bundle(1),), locale="en-US", include_usage_metadata=False
    )
    prompt = "\n".join(message["content"] for message in messages)
    assert _task().question in prompt
    assert "fact 1" in prompt
    assert "Task–environment context" not in prompt
    assert "Temporal anchor" not in prompt
    assert "legacy guidance" not in prompt


def test_reader_cache_key_has_no_method_condition(tmp_path):
    first = ContentCachedReader(
        SequenceModel([]), tmp_path / "reader.jsonl", model_id="m",
        prompt_version="p", locale="en-US", include_usage_metadata=False,
    )
    second = ContentCachedReader(
        SequenceModel([]), tmp_path / "reader.jsonl", model_id="m",
        prompt_version="p", locale="en-US", include_usage_metadata=False,
    )
    first_key = first._key(_brief(), (_bundle(1),))[0]
    second_key = second._key(_brief(), (_bundle(1),))[0]
    assert first_key == second_key


def test_online_methods_share_pool_and_never_load_evaluation(tmp_path):
    runner = object.__new__(ContextMvpRunner)
    runner.config = ContextMvpConfig(candidate_k=3)
    models = {
        "selector:set_without_context": SequenceModel([_response(("M1",))]),
        "selector:set_with_context": SequenceModel([_response(("M2",))]),
    }
    runner._cached_model = lambda task_id, role, version: models[role]
    reader_calls = []

    def reader(task, brief, method, bundles):
        reader_calls.append((method, tuple(bundle.memory_id for bundle in bundles)))
        return {
            "answer": "May",
            "cited_memory_ids": [],
            "rationale": "test",
            "raw_response": "Answer: May",
            "cache_key": method,
            "cached": False,
        }

    runner._reader = reader
    runner.evaluation_loader = lambda task_id: pytest.fail("evaluation leaked online")
    context = ContextBuilder(LongMemEvalContextAdapter()).build(_task())
    methods, _ = runner._online_methods(_task(), _brief(), context, _pool())
    assert tuple(methods) == METHODS
    assert reader_calls == [
        ("no_history", ()),
        ("hybrid_top4", ("M1", "M2", "M3")),
        ("set_without_context", ("M1",)),
        ("set_with_context", ("M2",)),
    ]


def test_legacy_result_rows_are_rejected_in_context_mvp_run(tmp_path):
    runner = object.__new__(ContextMvpRunner)
    runner.output_root = tmp_path
    runner.commit = "a" * 40
    runner.config_hash = "config"
    runner.online_tasks = ()
    runner.manifest = {"ids": []}
    runner.config = ContextMvpConfig()
    runner.protocol_version = context_mvp_module.PROTOCOL_VERSION
    runner.chat_budget = type("Budget", (), {"used": 0})()
    runner._assert_commit = lambda: None
    (tmp_path / "results.jsonl").write_text(
        json.dumps(
            {
                "protocol_version": "legacy_sequential_selector",
                "git_commit": runner.commit,
                "config_hash": "config",
                "task_id": "q1",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="mix protocols"):
        runner.run()


def test_context_mvp_config_has_fixed_budgets():
    config = ContextMvpConfig()
    assert (config.candidate_k, config.selected_k, config.selected_token_limit) == (
        12,
        4,
        2048,
    )
    assert config.chat_call_limit == 140


def test_cli_has_no_automatic_60_440_or_locomo_entry(monkeypatch):
    calls = []
    monkeypatch.setattr(context_mvp_module, "run_cli", lambda **kwargs: calls.append(kwargs))
    monkeypatch.setattr(sys, "argv", ["context-mvp"])
    context_mvp_module.main()
    assert calls == [{"task_ids": None}]


def test_chat_budget_hard_stops_at_140_requests(tmp_path):
    recorder = UsageRecorder(tmp_path / "usage.jsonl")
    recorder.record(
        UsageRecord("q", "selector", 140, 10, 5, 139, 1.0, cost_cny=0.1)
    )
    with pytest.raises(ChatCallLimitReached, match="140/140"):
        ChatBudget(recorder, 140).require_one()


def test_one_task_runs_end_to_end_and_writes_required_artifacts(tmp_path):
    task = _task()
    memory_id = "RT-D1-0"
    models = {
        "selector:set_without_context": SequenceModel([_response((memory_id,))]),
        "selector:set_with_context": SequenceModel([_response((memory_id,))]),
        "reader:no_history": SequenceModel(
            ["Answer: unknown\nUsed experience IDs: None\nRationale: no history"]
        ),
        "reader:hybrid_top4": SequenceModel(
            [f"Answer: August\nUsed experience IDs: {memory_id}\nRationale: history"]
        ),
        "reader:set_without_context": SequenceModel([]),
        "reader:set_with_context": SequenceModel([]),
        "judge:no_history": SequenceModel(
            ["Verdict: WRONG\nRationale: missing the answer"]
        ),
        "judge:hybrid_top4": SequenceModel(
            ["Verdict: CORRECT\nRationale: matches the answer"]
        ),
        "judge:set_without_context": SequenceModel([]),
        "judge:set_with_context": SequenceModel([]),
    }
    reader_invocations = 0

    def evaluation_loader(task_id):
        assert reader_invocations == 4
        return {
            "answer": "August",
            "answer_session_ids": ["s1"],
            "question_type": "temporal-reasoning",
            "turn_evidence": [{"session_id": "s1", "turn_index": 0}],
        }

    commit = "a" * 40
    runner = ContextMvpRunner(
        manifest={"ids": ["q1"]},
        commit=commit,
        output_root=tmp_path / commit / "dev12",
        online_tasks=(task,),
        evaluation_loader=evaluation_loader,
        embedder=lambda texts: [[1.0, 0.0] for _ in texts],
        tokenizer=CharacterTokenizer(),
        model_factory=lambda task_id, role: models[role],
        config=ContextMvpConfig(candidate_k=1),
    )
    original_reader = runner._reader

    def counted_reader(*args, **kwargs):
        nonlocal reader_invocations
        reader_invocations += 1
        return original_reader(*args, **kwargs)

    runner._reader = counted_reader
    row = runner._run_task(task)
    task_root = runner.output_root / "tasks" / "q1"
    assert row["candidate_diagnostic"]["candidate_hit_at_12"] is True
    assert row["methods"]["set_without_context"]["reader"]["cache_key"] == row[
        "methods"
    ]["set_with_context"]["reader"]["cache_key"]
    assert (task_root / "candidate_pool.json").is_file()
    assert (task_root / "retrieval_trace.json").is_file()
    assert (
        task_root
        / "methods"
        / "set_with_context"
        / "selection_result.json"
    ).is_file()
    without_prompt = (
        task_root
        / "methods"
        / "set_without_context"
        / "selector_prompt.md"
    ).read_text(encoding="utf-8")
    with_prompt = (
        task_root
        / "methods"
        / "set_with_context"
        / "selector_prompt.md"
    ).read_text(encoding="utf-8")
    assert "# Task–environment context" not in without_prompt
    assert "# Task–environment context" in with_prompt

    with (runner.output_root / "results.jsonl").open("w", encoding="utf-8") as output:
        output.write(json.dumps(row) + "\n")
    report = render_context_mvp_report(runner.output_root, expected=1)
    assert "已完成题数：1 / 1" in report
    assert "Candidate Hit@12：100.00%" in report
    assert "无环境与有环境集合变化率：0.00%" in report
