from types import SimpleNamespace

import httpx
import pytest
from openai import APIStatusError, BadRequestError

from llm import embeddings


def _error(status):
    response = httpx.Response(
        status,
        request=httpx.Request("POST", "https://api.siliconflow.cn/v1/embeddings"),
    )
    if status == 400:
        return BadRequestError("invalid", response=response, body={"code": 20015})
    return APIStatusError("server", response=response, body={})


def test_embedding_http_400_is_not_retried(monkeypatch):
    calls = []

    class Create:
        def create(self, **kwargs):
            calls.append(kwargs)
            raise _error(400)

    monkeypatch.setattr(
        embeddings,
        "OpenAI",
        lambda **kwargs: SimpleNamespace(embeddings=Create()),
    )

    with pytest.raises(RuntimeError, match="non-retryable"):
        embeddings.get_openai_embedding(["too long"], max_retries=5)

    assert len(calls) == 1


def test_embedding_http_500_keeps_retrying(monkeypatch):
    calls = []

    class Create:
        def create(self, **kwargs):
            calls.append(kwargs)
            if len(calls) == 1:
                raise _error(500)
            return SimpleNamespace(
                data=[SimpleNamespace(embedding=[1.0, 2.0])],
                usage=SimpleNamespace(prompt_tokens=1),
            )

    monkeypatch.setattr(
        embeddings,
        "OpenAI",
        lambda **kwargs: SimpleNamespace(embeddings=Create()),
    )
    monkeypatch.setattr(embeddings.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(embeddings, "EMBED_MODEL", "BAAI/bge-m3")

    assert embeddings.get_openai_embedding(["ok"], max_retries=1) == [
        [1.0, 2.0]
    ]
    assert len(calls) == 2
    assert {call["model"] for call in calls} == {"BAAI/bge-m3"}
