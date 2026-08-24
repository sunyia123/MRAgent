import json

import pytest

from experience_control.core.models import MemoryBundle
from experiments.run_longmemeval_mragent_baseline import (
    MODEL_ID,
    _SiliconFlowLLM,
    _completed_cache_is_equivalent,
    _configure_runtime,
    _support_bundles,
    _visible_task,
    run,
)
from llm.controller import LLM


def _task():
    return {
        "task_id": "q1",
        "conversation_id": "q1",
        "question": "What happened?",
        "temporal_anchor": "2026-01-01",
        "sessions": [
            {
                "session_index": 1,
                "date": "2025-12-01",
                "turns": [
                    {"turn_id": "D1:1", "role": "user", "content": "asked"},
                    {
                        "turn_id": "D1:2",
                        "role": "assistant",
                        "content": "answered",
                    },
                ],
            }
        ],
    }


def test_turn_policy_is_applied_before_mragent_preprocessing():
    user_only = _visible_task(_task(), "upstream_user_only")
    full = _visible_task(_task(), "full")

    assert [turn["turn_id"] for turn in user_only["sessions"][0]["turns"]] == [
        "D1:1"
    ]
    assert len(full["sessions"][0]["turns"]) == 2


def test_support_bundles_map_original_support_turns():
    class Event:
        origin = "D1:2"

    class Memory:
        episode_events = {"D1:2-1": Event()}

    class Backend:
        memory = Memory()
        _origin_ids = staticmethod(lambda origin: (origin,))

        @staticmethod
        def build_bundle(event_id):
            return MemoryBundle(
                "M-D1:2",
                "title",
                "answer",
                None,
                ("D1",),
                ("D1:2",),
                ("assistant:answered",),
            )

    bundles = _support_bundles(Backend(), ("D1:2",))

    assert [bundle.memory_id for bundle in bundles] == ["M-D1:2"]


def test_main_test_needs_explicit_authorization_before_loading_manifest():
    with pytest.raises(RuntimeError, match="explicit"):
        run("main_test", "full", allow_main_test=False)


def test_runtime_rebinds_the_already_imported_config_endpoint(monkeypatch):
    monkeypatch.setattr(
        "experiments.run_longmemeval_mragent_baseline._configure_siliconflow",
        lambda: monkeypatch.setenv("OPENAI_COMPATIBLE_API_KEY", "test-key"),
    )

    _configure_runtime("full")

    from common import config

    assert config.OPENROUTER_URL == "https://api.siliconflow.cn/v1"
    assert config.API_KEY == "test-key"


def test_upstream_llm_calls_are_bound_to_the_formal_model(monkeypatch):
    llm = object.__new__(_SiliconFlowLLM)
    monkeypatch.setattr(
        LLM, "chat_text", lambda self, **kwargs: kwargs["model"]
    )
    monkeypatch.setattr(
        LLM,
        "chat_markdown",
        lambda self, messages, **kwargs: kwargs["model"],
    )
    monkeypatch.setattr(
        LLM, "chat_with_tools_once", lambda self, **kwargs: kwargs["model"]
    )

    assert llm.chat_text(messages=[]) == MODEL_ID
    assert llm.chat_markdown([]) == MODEL_ID
    assert llm.chat_with_tools_once() == MODEL_ID


def test_equivalence_replay_rejects_cache_affected_by_normalization_fix(tmp_path):
    task_root = tmp_path / "q1"
    task_root.mkdir()
    rewrite_path = task_root / "rewrite.jsonl"
    value = {
        "session_1": {
            "topics": {"t1": "health"},
            "sentence": [{"id": "D1:1-1", "origin": "D1:1"}],
        }
    }
    rewrite_path.write_text(json.dumps(value) + "\n", encoding="utf-8")

    assert _completed_cache_is_equivalent(task_root) is True

    value["session_1"]["topics"]["t1"] = {"text": "health"}
    rewrite_path.write_text(json.dumps(value) + "\n", encoding="utf-8")

    assert _completed_cache_is_equivalent(task_root) is False


def test_equivalence_replay_rejects_hallucinated_empty_session(tmp_path):
    task_root = tmp_path / "q1"
    task_root.mkdir()
    value = {
        "session_1": {
            "topics": {},
            "personal_sentences": [],
            "sentence": [{"id": "D1:1-1", "origin": "D1:1"}],
        }
    }
    (task_root / "rewrite.jsonl").write_text(
        json.dumps(value) + "\n",
        encoding="utf-8",
    )

    assert _completed_cache_is_equivalent(
        task_root,
        {"session_1": "time:2024/01/01"},
    ) is False
