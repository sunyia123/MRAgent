from experience_control.core.context import ContextState
from experience_control.core.models import MemoryBundle, TaskBrief
from experience_control.reader.fixed import FixedReader


class FakeMarkdownModel:
    def __init__(self, responses=None):
        self.messages = None
        self.responses = list(
            responses
            or ["答案：Two visits\n使用的记忆：M-D1:1, M-NOT-AVAILABLE\n依据：Both dates are cited."]
        )

    def chat_markdown(self, messages, *, temperature):
        self.messages = messages
        return self.responses.pop(0)


def test_fixed_reader_only_exposes_selected_bundle_cards():
    model = FakeMarkdownModel()
    reader = FixedReader(model, temperature=0.1)
    task = TaskBrief("q", "count", (), (), (), None, "How many?")
    bundle = MemoryBundle(
        "M-D1:1", "visit", "one visit", None, ("D1",), ("D1:1",), ("source",),
        retrieval_scores={"fusion": 99.0},
    )

    result = reader.answer(task, (bundle,))
    prompt = model.messages[1]["content"]

    assert result.answer == "Two visits"
    assert result.cited_memory_ids == ("M-D1:1",)
    assert "99.0" not in prompt
    assert "M-NOT-AVAILABLE" not in prompt


def test_fixed_reader_retries_invalid_markdown_with_same_selected_memories():
    model = FakeMarkdownModel(
        ["无法解析", "答案：Two visits\n使用的记忆：M-D1:1\n依据：日期记录"]
    )
    reader = FixedReader(model, max_retries=1)
    task = TaskBrief("q", "count", (), (), (), None, "How many?")
    bundle = MemoryBundle(
        "M-D1:1", "visit", "one visit", None, ("D1",), ("D1:1",), ("source",)
    )

    result = reader.answer(task, (bundle,))

    assert result.answer == "Two visits"
    assert "上次输出无法解析" in model.messages[-1]["content"]


def test_contextual_reader_rejects_citations_outside_the_final_set():
    model = FakeMarkdownModel(
        [
            "Answer: May\nUsed experience IDs: M2\nRationale: cited M2.",
            "Answer: May\nUsed experience IDs: M1\nRationale: M1 states May.",
        ]
    )
    reader = FixedReader(model, max_retries=1)
    task = TaskBrief("q1", "answer", (), (), (), None, "When?")
    bundle = MemoryBundle(
        "M1", "event", "May", None, ("D1",), ("D1:1",), ("May",)
    )
    context = ContextState(
        "q1", "longmemeval", "en-US", None, "temporal", (), {}, {}, {}, "v1"
    )

    result = reader.answer(task, (bundle,), context=context)

    assert result.cited_memory_ids == ("M1",)
    assert "outside the final set" in model.messages[-1]["content"]
