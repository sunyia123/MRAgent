import json
from dataclasses import replace

from experience_control.core.context import ContextState
from experience_control.core.models import MemoryBundle, OnlineTask, ReaderResult, TaskBrief
from experience_control.evaluation import JudgeRunner
from experience_control.feedback.reviewer_cache import (
    ContentCachedSetContributionReviewer,
)
from experience_control.feedback import ReviewFeatures
from experience_control.reader import ContentCachedReader
from test_contextual_feedback import EN_REVIEW


class SequenceModel:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def chat_markdown(self, messages, *, temperature):
        self.calls.append((messages, temperature))
        return self.responses.pop(0)


def _context(anchor="2026-08-23"):
    return ContextState(
        "q1", "longmemeval", "en-US", anchor, "temporal", ("Alice",),
        {"cutoff": anchor}, {}, {}, "context-v1"
    )


def _brief(method):
    return TaskBrief(
        f"{method}:q1", "answer", (), (), (), "2026-08-23",
        "When did Alice finish?"
    )


def _task():
    return OnlineTask("q1", "c1", "When did Alice finish?", "2026-08-23", ())


def _bundle(memory_id="M1"):
    return MemoryBundle(
        memory_id, memory_id, "Alice finished in May.", "2026-05-01",
        ("D1",), ("D1:1",), ("Alice finished in May.",)
    )


def test_contextual_reader_cache_ignores_method_but_includes_environment(tmp_path):
    model = SequenceModel([
        "Answer: May\nUsed experience IDs: M1\nRationale: M1 states the date.",
        "Answer: May\nUsed experience IDs: M1\nRationale: M1 states the date.",
    ])
    reader = ContentCachedReader(
        model, tmp_path / "reader.jsonl", model_id="deepseek-v4-flash"
    )
    first = reader.answer(_brief("L4"), (_bundle(),), context=_context())
    replay = reader.answer(_brief("L5"), (_bundle(),), context=_context())
    changed = reader.answer(
        _brief("L5"), (_bundle(),), context=_context("2026-09-01")
    )
    assert first.cached is False and replay.cached is True and changed.cached is False
    assert first.cache_key == replay.cache_key != changed.cache_key
    assert len(model.calls) == 2
    stored = json.loads((tmp_path / "reader.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert stored["input"]["language"] == "en-US"
    assert stored["input"]["concept_contract_version"]


def test_reviewer_cache_uses_actual_context_set_trace_and_outcome(tmp_path):
    model = SequenceModel([EN_REVIEW])
    reviewer = ContentCachedSetContributionReviewer(
        model, tmp_path / "reviewer.jsonl", model_id="deepseek-v4-flash"
    )
    bundles = (_bundle("M1"), replace(_bundle("M2"), summary="background"))
    result = ReaderResult("May", ("M1",), "M1 states the date", "raw")
    first = reviewer.review(
        _task(), _context(), bundles, result, result_correct=True
    )
    second = reviewer.review(
        _task(), _context(), tuple(reversed(bundles)), result, result_correct=True
    )
    assert first.cached is False and second.cached is True
    assert first.cache_key == second.cache_key
    assert len(model.calls) == 1
    stored = json.loads(
        (tmp_path / "reviewer.jsonl").read_text(encoding="utf-8").splitlines()[0]
    )
    assert stored["input"]["question_hash"]
    assert stored["input"]["max_proposed_rules"] == 3


def test_reviewer_cache_changes_with_question_and_rule_budget(tmp_path):
    model = SequenceModel([EN_REVIEW, EN_REVIEW, EN_REVIEW])
    reviewer = ContentCachedSetContributionReviewer(
        model, tmp_path / "reviewer.jsonl", model_id="deepseek-v4-flash"
    )
    bundles = (_bundle("M1"), replace(_bundle("M2"), summary="background"))
    result = ReaderResult("May", ("M1",), "M1 states the date", "raw")

    original = reviewer.review(
        _task(), _context(), bundles, result, result_correct=True
    )
    changed_question = reviewer.review(
        replace(_task(), question="Which month did Alice finish?"),
        _context(),
        bundles,
        result,
        result_correct=True,
    )
    changed_budget = reviewer.review(
        _task(),
        _context(),
        bundles,
        result,
        result_correct=True,
        max_proposed_rules=2,
    )

    assert len({original.cache_key, changed_question.cache_key, changed_budget.cache_key}) == 3
    assert len(model.calls) == 3


def test_reviewer_ablation_features_are_part_of_the_content_cache_key(tmp_path):
    model = SequenceModel([EN_REVIEW, EN_REVIEW])
    reviewer = ContentCachedSetContributionReviewer(
        model, tmp_path / "reviewer.jsonl", model_id="deepseek-v4-flash"
    )
    bundles = (_bundle("M1"), replace(_bundle("M2"), summary="background"))
    result = ReaderResult("May", ("M1",), "M1 states the date", "raw")
    full = reviewer.review(
        _task(), _context(), bundles, result, result_correct=True
    )
    without_trace = reviewer.review(
        _task(),
        _context(),
        bundles,
        result,
        result_correct=True,
        features=ReviewFeatures(include_reader_trace=False),
    )
    assert full.cache_key != without_trace.cache_key
    assert len(model.calls) == 2


def test_english_judge_cache_includes_language_and_model(tmp_path):
    model = SequenceModel(["Verdict: CORRECT\nRationale: Equivalent answer."])
    judge = JudgeRunner(
        model,
        tmp_path / "judge.jsonl",
        model_id="deepseek-v4-flash",
    )
    result = judge.evaluate_offline(
        task_id="q1",
        question="When did Alice finish?",
        reference_answer="May",
        predicted_answer="In May",
        language="en-US",
    )
    assert result.correct is True
    stored = json.loads((tmp_path / "judge.jsonl").read_text(encoding="utf-8"))
    assert stored["input"]["language"] == "en-US"
