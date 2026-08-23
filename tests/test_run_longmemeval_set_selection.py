import json

import pytest

from experience_control.core.models import OnlineTask
from experience_control.retrieval.embedding_cache import EmbeddingCache
from experiments.freeze_set_selection_config import freeze_configuration
from experiments.run_longmemeval_set_selection import (
    SetSelectionExperimentConfig,
    SetSelectionLongMemEvalRunner,
)


class SequenceModel:
    def __init__(self, role, responses, events):
        self.role = role
        self.responses = iter(responses)
        self.events = events
        self.calls = []

    def chat_markdown(self, messages, *, temperature):
        self.events.append(self.role)
        self.calls.append(messages)
        return next(self.responses)


class CharacterTokenizer:
    is_fast = True

    def __call__(self, text, *, add_special_tokens, return_offsets_mapping):
        return {
            "input_ids": list(range(len(text))),
            "offset_mapping": [(index, index + 1) for index in range(len(text))],
        }


def _batch_response(first_score=3, second_score=1):
    return (
        "## 记忆 RT-D1-1\n"
        f"分值：{first_score}\n理由：独立相关。\n\n"
        "## 记忆 RT-D1-2\n"
        f"分值：{second_score}\n理由：独立相关。"
    )


def _set_response(ids, relation="无"):
    selected = "\n".join(f"- {memory_id}" for memory_id in ids) or "无"
    relations = "无" if relation == "无" else f"- {relation}"
    return (
        f"最终选择：\n{selected}\n"
        "选择依据：集合足以回答。\n"
        "充分性：充分\n置信度：0.90\n"
        f"关系：\n{relations}\n"
        "仍缺信息：无\n是否需要复核：否"
    )


def _reader(answer, ids="无"):
    return f"答案：{answer}\n使用的记忆：{ids}\n依据：按给定记忆回答。"


def test_formal_runner_reuses_l4_and_content_caches(tmp_path):
    events = []
    task = OnlineTask(
        task_id="q1",
        conversation_id="q1",
        question="用户最后去了哪里？",
        temporal_anchor="2026-01-03",
        sessions=(
            {
                "session_id": "official-1",
                "session_index": 1,
                "date": "2026-01-01",
                "turns": [
                    {"turn_id": "D1:1", "role": "user", "content": "计划去北京"},
                    {"turn_id": "D1:2", "role": "assistant", "content": "后来改去上海"},
                ],
            },
        ),
    )
    models = {
        "l3_batch_scorer": SequenceModel(
            "l3_batch_scorer", [_batch_response()], events
        ),
        "l4_set_selector": SequenceModel(
            "l4_set_selector",
            [_set_response(("RT-D1-1", "RT-D1-2"), "RT-D1-1 与 RT-D1-2：互补 — 计划被更新")],
            events,
        ),
        "l5_set_verifier": SequenceModel(
            "l5_set_verifier", [_set_response(("RT-D1-2",))], events
        ),
        "l6_control_verifier": SequenceModel(
            "l6_control_verifier", [_batch_response()], events
        ),
        "reader": SequenceModel(
            "reader",
            [
                _reader("不知道"),
                _reader("上海", "RT-D1-1,RT-D1-2"),
                _reader("北京", "RT-D1-1"),
                _reader("上海", "RT-D1-2"),
            ],
            events,
        ),
        "judge": SequenceModel(
            "judge",
            [
                "判定：错误\n理由：未回答。",
                "判定：正确\n理由：答案一致。",
                "判定：错误\n理由：地点错误。",
            ],
            events,
        ),
    }

    def evaluation_loader(task_id):
        events.append("evaluation")
        return {
            "answer": "上海",
            "answer_session_ids": ["official-1"],
            "question_type": "knowledge-update",
            "turn_evidence": [{"session_id": "official-1", "turn_index": 1}],
        }

    runner = SetSelectionLongMemEvalRunner(
        manifest={"ids": ["q1"], "dataset": "LongMemEval", "split": "development"},
        commit="set-commit",
        output_root=tmp_path / "run",
        online_tasks=[task],
        evaluation_loader=evaluation_loader,
        embedder=lambda texts: [
            [float("上海" in text), float("北京" in text)] for text in texts
        ],
        tokenizer=CharacterTokenizer(),
        model_factory=lambda task_id, role: models[role],
        config=SetSelectionExperimentConfig(),
    )
    runner.embedding_cache = EmbeddingCache(tmp_path / "embedding-cache")

    assert runner.run() == 1

    row = json.loads((tmp_path / "run" / "results.jsonl").read_text(encoding="utf-8"))
    assert row["protocol"] == "longmemeval-set-selection-v1"
    assert set(row["methods"]) == {"L0", "L1", "L3", "L4", "L5", "L6", "L7"}
    assert len(models["l3_batch_scorer"].calls) == 1
    assert len(models["l4_set_selector"].calls) == 1
    assert len(models["l5_set_verifier"].calls) == 1
    assert len(models["l6_control_verifier"].calls) == 1
    assert row["methods"]["L5"]["selection_trace"]["base_l4_selection"] == row["methods"]["L4"]["selection_trace"]
    assert row["methods"]["L6"]["selection_trace"]["base_l4_selection"] == row["methods"]["L4"]["selection_trace"]
    assert row["methods"]["L4"]["reader"]["cache_key"] == row["methods"]["L1"]["reader"]["cache_key"]
    assert row["methods"]["L6"]["reader"]["cache_key"] == row["methods"]["L7"]["reader"]["cache_key"]
    assert len(models["reader"].calls) == 4
    assert len(models["judge"].calls) == 3
    assert events.index("evaluation") > max(
        index for index, event in enumerate(events) if event == "reader"
    )
    assert row["embedding_cache"]["preprocessing_version"] == "raw-turn-chunk-v3"
    assert runner.run() == 0


def test_freeze_requires_one_complete_development_result_per_manifest_id(tmp_path):
    manifest = {"ids": ["q1", "q2"]}

    with pytest.raises(RuntimeError, match="all 60 development tasks"):
        freeze_configuration(
            manifest=manifest,
            commit="set-commit",
            development_root=tmp_path,
        )
