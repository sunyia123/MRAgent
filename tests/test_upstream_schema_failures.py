import pytest

from agent.agent import Agent
from common import config


class InvalidJsonLLM:
    def chat_text(self, **kwargs):
        return {"sentence": []}


def _agent_without_memory() -> Agent:
    agent = object.__new__(Agent)
    agent.llm = InvalidJsonLLM()
    agent.tags = set()
    return agent


def test_rewrite_halts_instead_of_returning_invalid_schema():
    with pytest.raises(ValueError, match="rewrite output failed schema validation"):
        _agent_without_memory().rewrite("invalid input")


def test_keyword_extraction_halts_instead_of_calling_missing_repair_api():
    with pytest.raises(ValueError, match="keyword output failed schema validation"):
        _agent_without_memory().extract_keys([])


def test_rewrite_normalizes_session_origin_only_when_visible_in_source():
    rewrite = {
        "sentence": [
            {"origin": "session_32:1", "id": "session_32:1-9"},
            {"origin": "session_32", "id": "session_32-9"},
        ]
    }

    Agent._normalize_sentence_ids(
        rewrite,
        "Session session_32:\ntime:2024-01-01\ndia_id:D32:1 user:Hello",
    )

    assert rewrite["sentence"] == [
        {"origin": "D32:1", "id": "D32:1-1"},
        {"origin": "D32:1", "id": "D32:1-2"},
    ]


def test_empty_longmemeval_session_is_local_empty_memory(monkeypatch):
    agent = _agent_without_memory()
    monkeypatch.setattr(config, "DATASET", "LM")
    monkeypatch.setattr(
        agent.llm,
        "chat_text",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("LLM called")),
    )

    result = agent.rewrite("Session session_32:\ntime:2023/01/24 (Tue) 14:47")

    assert result == {
        "conversation_time": "2023-01-24",
        "sentence": [],
        "topics": {},
        "personal_sentences": [],
    }


def test_empty_rewrite_session_skips_keyword_llm(tmp_path, monkeypatch):
    agent = _agent_without_memory()
    monkeypatch.setattr(
        agent.llm,
        "chat_text",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("LLM called")),
    )
    rewrite_path = tmp_path / "rewrite.jsonl"
    keyword_path = tmp_path / "keyword.jsonl"
    rewrite_path.write_text(
        '{"session_32":{"conversation_time":"2023-01-24",'
        '"sentence":[],"topics":{},"personal_sentences":[]}}\n',
        encoding="utf-8",
    )

    agent.extract_keyword(str(keyword_path), str(rewrite_path), 0)

    assert keyword_path.read_text(encoding="utf-8") == '{"sentence": []}\n'
