from types import SimpleNamespace

from common import config
from llm.controller import LLM


class FakeCompletions:
    def __init__(self):
        self.request = None

    def create(self, **request):
        self.request = request
        return iter(
            [
                SimpleNamespace(
                    choices=[SimpleNamespace(delta=SimpleNamespace(content="答案"))]
                ),
                SimpleNamespace(
                    choices=[SimpleNamespace(delta=SimpleNamespace(content="：OK"))]
                ),
            ]
        )


def test_stream_text_collects_content_and_applies_bounded_provider_options(monkeypatch):
    completions = FakeCompletions()
    llm = object.__new__(LLM)
    llm.client = SimpleNamespace(
        chat=SimpleNamespace(completions=completions)
    )
    monkeypatch.setattr(config, "LLM_MAX_TOKENS", 4096)
    monkeypatch.setattr(config, "LLM_DISABLE_THINKING", True)

    result = llm._stream_text(
        [{"role": "user", "content": "test"}], "model", 0.1
    )

    assert result == "答案：OK"
    assert completions.request["stream"] is True
    assert completions.request["max_tokens"] == 4096
    assert completions.request["extra_body"] == {"enable_thinking": False}
