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


def test_nonstream_markdown_exposes_provider_usage_once(monkeypatch):
    llm = object.__new__(LLM)
    llm._last_call_attempts = 0
    llm._last_markdown_usage = None
    completion = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="# 完成"))],
        usage=SimpleNamespace(prompt_tokens=15, completion_tokens=2),
    )

    def fake_chat_with_tool(**kwargs):
        llm._last_call_attempts = 1
        return completion

    llm.chat_with_tool = fake_chat_with_tool
    monkeypatch.setattr(config, "LLM_STREAM_TEXT", False)

    assert llm.chat_markdown([], temperature=0.1) == "# 完成"
    assert llm.consume_markdown_usage() == {
        "prompt_tokens": 15,
        "completion_tokens": 2,
        "retries": 0,
    }
    assert llm.consume_markdown_usage() is None


def test_nonstream_markdown_exposes_failed_attempt_count(monkeypatch):
    llm = object.__new__(LLM)
    llm._last_call_attempts = 0
    llm._last_markdown_usage = None

    def fail_chat_with_tool(**kwargs):
        llm._last_call_attempts = 2
        raise RuntimeError("failed")

    llm.chat_with_tool = fail_chat_with_tool
    monkeypatch.setattr(config, "LLM_STREAM_TEXT", False)

    import pytest

    with pytest.raises(RuntimeError, match="failed"):
        llm.chat_markdown([], temperature=0.1)
    assert llm.consume_markdown_usage() == {
        "prompt_tokens": None,
        "completion_tokens": None,
        "retries": 1,
    }
