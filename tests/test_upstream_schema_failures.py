import pytest

from agent.agent import Agent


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
