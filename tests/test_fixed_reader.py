from experience_control.core.models import MemoryBundle, TaskBrief
from experience_control.reader.fixed import FixedReader


class FakeMarkdownModel:
    def __init__(self):
        self.messages = None

    def chat_markdown(self, messages, *, temperature):
        self.messages = messages
        return "答案：Two visits\n使用的记忆：M-D1:1, M-NOT-AVAILABLE\n依据：Both dates are cited."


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
