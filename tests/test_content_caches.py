import json

from experience_control.core.models import MemoryBundle, TaskBrief
from experience_control.evaluation import JudgeRunner, UsageRecorder
from experience_control.reader import ContentCachedReader
from experience_control.storage import CachedMarkdownModel


class SequenceModel:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def chat_markdown(self, messages, *, temperature):
        self.calls.append((messages, temperature))
        return next(self.responses)


def _task(task_id="q1"):
    return TaskBrief(
        task_id=task_id,
        objective="回答用户问题",
        known_information=(),
        unresolved_requirements=("地点",),
        exclusions=(),
        temporal_anchor=None,
        raw_question="去了哪里？",
    )


def _bundle(memory_id, text):
    return MemoryBundle(
        memory_id=memory_id,
        title=f"记忆 {memory_id}",
        summary=text,
        timestamp="2026-01-01",
        source_session_ids=("D1",),
        source_turn_ids=(f"D1:{memory_id}",),
        source_texts=(text,),
    )


def test_reader_cache_uses_question_and_canonical_memory_content(tmp_path):
    model = SequenceModel(["答案：上海\n使用的记忆：m2\n依据：记忆明确给出。"])
    reader = ContentCachedReader(
        model,
        tmp_path / "reader.jsonl",
        model_id="deepseek-v4-flash",
    )
    m1 = _bundle("m1", "用户提到了北京。")
    m2 = _bundle("m2", "用户后来去了上海。")

    first = reader.answer(_task("L3:q1"), (m2, m1))
    second = reader.answer(_task("L4:q1"), (m1, m2))

    assert first.cached is False
    assert second.cached is True
    assert first.cache_key == second.cache_key
    assert second.result.cited_memory_ids == ("m2",)
    assert len(model.calls) == 1
    stored = json.loads((tmp_path / "reader.jsonl").read_text(encoding="utf-8"))
    assert "method" not in stored["input"]
    assert stored["input"]["selected_memory_ids"] == ["m1", "m2"]


def test_markdown_cache_uses_actual_messages_not_method_label(tmp_path):
    model = SequenceModel(["判断：纳入"])
    cache = CachedMarkdownModel(
        model,
        tmp_path / "calls.jsonl",
        model_id="deepseek-v4-flash",
        prompt_version="selector-v1",
    )
    messages = [{"role": "user", "content": "# 候选\n同一内容"}]

    assert cache.chat_markdown(messages, temperature=0.1) == "判断：纳入"
    assert cache.chat_markdown(messages, temperature=0.1) == "判断：纳入"

    assert len(model.calls) == 1
    assert cache.cache_hits == [False, True]
    stored = json.loads((tmp_path / "calls.jsonl").read_text(encoding="utf-8"))
    assert "method" not in stored


def test_judge_cache_deduplicates_same_answer_across_methods(tmp_path):
    model = SequenceModel(["判定：正确\n理由：语义一致。"])
    usage = UsageRecorder(tmp_path / "usage.jsonl")
    judge = JudgeRunner(model, tmp_path / "judge.jsonl", usage_recorder=usage)

    first = judge.evaluate_offline(
        task_id="L3:q1",
        question="去了哪里？",
        reference_answer="上海",
        predicted_answer="上海",
    )
    second = judge.evaluate_offline(
        task_id="L4:q1",
        question="去了哪里？",
        reference_answer="上海",
        predicted_answer="上海",
    )

    assert first.cached is False
    assert second.cached is True
    assert first.cache_key == second.cache_key
    assert second.task_id == "L4:q1"
    assert len(model.calls) == 1
    assert len(usage.records()) == 1
    stored = json.loads((tmp_path / "judge.jsonl").read_text(encoding="utf-8"))
    assert stored["input"]["task_id"] == "L3:q1"
