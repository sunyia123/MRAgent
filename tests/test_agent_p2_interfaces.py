import inspect

import numpy as np

from agent.agent import Agent
from common import config
from memory.controller import MemoryController
from memory.system import EpisodeEvent, KeyNode, MemorySystem, Topic


class FakeLLM:
    def __init__(self):
        self.markdown_calls = 0

    def chat_markdown(self, messages, *, temperature, model=None):
        self.markdown_calls += 1
        if self.markdown_calls == 1:
            return "检索时间：无\n- 关键词：Alice\n  备选：无"
        return "答案：She visited a doctor.\n使用的记忆：M-D1:1\n依据：The selected turn states it."

    def chat_text(self, **kwargs):
        return {
            "keywords": [{"id": "Alice", "alternatives": []}],
            "relations": None,
            "question_time": None,
        }

    def chat_with_tools_once(self, **kwargs):
        return "baseline answer", []


def _agent():
    memory = MemorySystem()
    memory.raw_text = {"D1": {"D1:1": "user:Alice visited a doctor."}}
    event = EpisodeEvent(
        "D1:1-1", "Alice visited a doctor.", "D1:1", np.array([1.0, 0.0])
    )
    memory.episode_events[event.event_id] = event
    memory.keys["Alice"] = KeyNode("Alice")
    memory.key_to_values["Alice"].add((event.event_id, event.origin))
    memory.topic_id_list = ["D1:t1"]
    memory.topic_embeddings = [np.array([1.0, 0.0])]
    memory.topic_sentence_list = ["D1:t1:health"]
    topic = Topic("D1:t1", "health")
    topic.event_list.append(event.event_id)
    memory.topic_dict[topic.topic_id] = topic
    llm = FakeLLM()
    controller = MemoryController(memory, llm)
    return Agent(llm, memory, controller), llm


def test_candidate_pool_and_fixed_reader_are_separate_and_markdown_based():
    agent, llm = _agent()
    pool = agent.retrieve_candidate_events(
        "What did Alice do?", np.array([1.0, 0.0]), None, candidate_k=12
    )
    result = agent.answer_with_selected_bundles(
        "What did Alice do?", pool.candidates, question_date=None
    )

    assert pool.candidates[0].memory_id == "M-D1:1"
    assert pool.candidates[0].retrieval_scores["fusion"] > 0
    assert agent.last_candidate_trace[0]["rank"] == 1
    assert agent.last_candidate_trace[0]["source_turn_ids"] == ["D1:1"]
    assert result.answer == "She visited a doctor."
    assert llm.markdown_calls == 2


def test_candidate_retrieval_signature_has_no_evaluation_inputs():
    assert tuple(inspect.signature(Agent.retrieve_candidate_events).parameters) == (
        "self",
        "question",
        "question_emb",
        "question_date",
        "candidate_k",
    )


def test_original_answer_question_does_not_depend_on_new_candidate_method(monkeypatch):
    agent, _ = _agent()
    monkeypatch.setattr(
        agent,
        "retrieve_candidate_events",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("new path used")),
    )

    answer, support = agent.answer_question(
        "What did Alice do?", category=4, question_emb=np.array([1.0, 0.0])
    )

    assert answer == "baseline answer"
    assert support == []


def test_full_turn_policy_keeps_assistant_event_in_graph(monkeypatch):
    memory = MemorySystem()
    memory.raw_text = {"D1": {"D1:2": "assistant:Take a walk"}}
    memory.embeddings = {"D1:2-1": np.array([1.0, 0.0])}
    agent = Agent(FakeLLM(), memory, MemoryController(memory))
    events = {
        "conversation_time": "2023-03-01",
        "topics": {},
        "personal_sentences": [],
        "sentence": [
            {
                "id": "D1:2-1",
                "origin": "D1:2",
                "time": "2023-03-01",
                "topic": [],
                "tag": "health",
                "text": "The assistant suggested a walk.",
            }
        ],
    }
    monkeypatch.setattr(config, "dataset", "LM")
    monkeypatch.setattr(config, "LM_TURN_POLICY", "full")

    agent.store_event_new(events, {"sentence": []}, session_id=1)

    assert memory.episode_events["D1:2-1"].origin == "D1:2"


def test_graph_store_skips_non_object_personal_items_without_dropping_events(
    monkeypatch,
):
    agent, _ = _agent()
    monkeypatch.setattr(config, "dataset", "LM")
    monkeypatch.setattr(config, "LM_TURN_POLICY", "upstream_user_only")
    events = {
        "conversation_time": "2023-03-01",
        "topics": {},
        "personal_sentences": ["Alice likes walking."],
        "sentence": [],
    }

    agent.store_event_new(events, {"sentence": []}, session_id=1)

    assert agent.memory.episode_events["D1:1-1"].text == "Alice visited a doctor."
    assert agent.memory.persona_list == {}


def test_topic_store_accepts_upstream_object_text_shapes():
    memory = MemorySystem()
    memory.topic_id_list = ["D1:t1", "D1:t2"]

    memory.add_topics(
        {
            "t1": {"text": "Political discourse", "tag": "politics"},
            "t2": {"id": "t2", "name": "Popular albums"},
        },
        {},
        session_id=1,
    )

    assert memory.topic_sentence_list == [
        "D1:t1:Political discourse",
        "D1:t2:Popular albums",
    ]
