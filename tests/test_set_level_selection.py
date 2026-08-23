from dataclasses import replace

import numpy as np

from experience_control.core.models import (
    CandidatePool,
    MemoryBundle,
    ReaderResult,
    TaskBrief,
    MemoryRelation,
)
from experience_control.feedback.set_contribution_reviewer import (
    SetContributionReviewer,
)
from experience_control.retrieval.hybrid_retriever import (
    HybridRetriever,
    apply_sidecar_adjustments,
)
from experience_control.retrieval.token_chunker import TokenChunker
from experience_control.selection.batch_pointwise_scorer import (
    BatchPointwiseScorer,
)
from experience_control.selection.set_control_verifier import SetControlVerifier
from experience_control.selection.set_selector import SetSelector
from experience_control.selection.set_verifier import SetVerifier
from experience_control.storage.sidecar_store import SidecarStore


class SequenceModel:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def chat_markdown(self, messages, *, temperature):
        self.calls.append(messages)
        return next(self.responses)


class CharacterTokenizer:
    is_fast = True

    def __call__(self, text, *, add_special_tokens, return_offsets_mapping):
        return {
            "input_ids": list(range(len(text))),
            "offset_mapping": [(index, index + 1) for index in range(len(text))],
        }


def _bundle(index, summary=None):
    return MemoryBundle(
        memory_id=f"RT-D1-{index}",
        title=f"turn {index}",
        summary=summary or f"fact {index}",
        timestamp="2025-01-01",
        source_session_ids=("D1",),
        source_turn_ids=(f"D1:{index}",),
        source_texts=(summary or f"fact {index}",),
    )


def _pool(count=3):
    return CandidatePool(
        task_id="q1",
        candidates=tuple(_bundle(index) for index in range(1, count + 1)),
        candidate_k=count,
        retrieval_policy="rrf",
        source_commit="raw-turn-v1",
    )


def _task():
    return TaskBrief(
        task_id="q1",
        objective="answer",
        known_information=(),
        unresolved_requirements=("find sufficient information",),
        exclusions=("no labels",),
        temporal_anchor="2025-02-01",
        raw_question="What happened?",
    )


def _batch_response(scores):
    return "\n\n".join(
        f"## 记忆 {memory_id}\n分值：{score}\n理由：独立判断。"
        for memory_id, score in scores
    )


def _set_response(selected, *, confidence="0.82", relation="无"):
    selected_text = "无" if not selected else "\n".join(
        f"- {memory_id}" for memory_id in selected
    )
    relation_text = "无" if relation == "无" else f"- {relation}"
    return (
        f"最终选择：\n{selected_text}\n"
        "选择依据：当前集合覆盖任务信息。\n"
        "充分性：充分\n"
        f"置信度：{confidence}\n"
        f"关系：\n{relation_text}\n"
        "仍缺信息：无\n"
        "是否需要复核：否"
    )


def test_l3_and_l4_each_make_one_selection_call():
    l3_model = SequenceModel(
        [_batch_response((("RT-D1-1", 3), ("RT-D1-2", 1), ("RT-D1-3", 0)))]
    )
    l4_model = SequenceModel(
        [_set_response(("RT-D1-1", "RT-D1-2"), relation="RT-D1-1 与 RT-D1-2：互补 — 信息互补")]
    )

    l3 = BatchPointwiseScorer(l3_model).score(
        _task(), _pool(), max_selected_items=4, max_selected_tokens=10000
    )
    l4 = SetSelector(l4_model).select(
        _task(), _pool(), max_selected_items=4, max_selected_tokens=10000
    )

    assert len(l3_model.calls) == l3.model_call_count == 1
    assert len(l4_model.calls) == l4.model_call_count == 1
    assert [bundle.memory_id for bundle in l3.selected_bundles] == ["RT-D1-1"]
    assert [bundle.memory_id for bundle in l4.selected_bundles] == [
        "RT-D1-1",
        "RT-D1-2",
    ]
    assert "禁止分析候选之间的任何关系" in l3_model.calls[0][0]["content"]
    assert all(
        f"fact {index}" in l3_model.calls[0][1]["content"]
        for index in range(1, 4)
    )
    assert l4.verification_reasons == ("selected_multiple", "relation_declared")


def test_l5_l6_reuse_one_l4_result_and_use_the_same_trigger():
    l4 = SetSelector(
        SequenceModel(
            [_set_response(("RT-D1-1", "RT-D1-2"), relation="RT-D1-1 与 RT-D1-2：互补 — 信息互补")]
        )
    ).select(_task(), _pool(), max_selected_items=4, max_selected_tokens=10000)
    relation_model = SequenceModel([_set_response(("RT-D1-1",))])
    blind_model = SequenceModel(
        [_batch_response((("RT-D1-1", 3), ("RT-D1-2", 1), ("RT-D1-3", 0)))]
    )

    l5 = SetVerifier(relation_model).verify(
        _task(), _pool(), l4, max_selected_items=4, max_selected_tokens=10000
    )
    l6 = SetControlVerifier(blind_model).verify(
        _task(), _pool(), l4, max_selected_items=4, max_selected_tokens=10000
    )

    assert l5.triggered is l6.triggered is True
    assert l5.trigger_reasons == l6.trigger_reasons == l4.verification_reasons
    assert len(relation_model.calls) == len(blind_model.calls) == 1
    assert l5.model_call_count == l6.model_call_count == 1
    assert l5.removed_memory_ids == ("RT-D1-2",)
    assert [bundle.memory_id for bundle in l6.selected_bundles] == ["RT-D1-1"]


def test_set_reviewer_covers_the_full_set_in_one_call():
    model = SequenceModel(
        [
            "## 记忆 RT-D1-1\n"
            "判断：有帮助\n置信度：高\n证据充分：是\n"
            "依据：提供时间。\n后续使用：用于已发生事件。\n\n"
            "## 记忆 RT-D1-2\n"
            "判断：造成误导\n置信度：中\n证据充分：是\n"
            "依据：状态不匹配。\n后续使用：只用于计划类问题。\n\n"
            "## 关系更新\n"
            "- RT-D1-1 与 RT-D1-2：avoid_for — 已完成事件"
        ]
    )

    review = SetContributionReviewer(model).review(
        _task(),
        _pool(2).candidates,
        ReaderResult("answer", ("RT-D1-1",), "reason", "raw"),
        result_correct=False,
    )

    assert len(model.calls) == review.model_call_count == 1
    assert [item.label for item in review.items] == ["有帮助", "造成误导"]
    assert review.relations[0].relation_type == "avoid_for"


def test_raw_turn_chunk_v3_uses_sentence_boundary_and_parent_max_retrieval():
    long_text = "a" * 470 + ". " + "beta " * 70
    parent = _bundle(1, long_text)
    other = _bundle(2, "unrelated")
    chunked = TokenChunker(CharacterTokenizer()).chunk((parent, other))
    parent_chunks = chunked.chunks_for_parent(0)

    assert chunked.preprocessing_version == "raw-turn-chunk-v3"
    assert parent_chunks[0].token_end <= 512
    assert parent_chunks[0].text.endswith(". ")
    assert parent_chunks[1].token_start == parent_chunks[0].token_end - 64
    assert parent_chunks[0].next_chunk_id == parent_chunks[1].chunk_id
    assert parent_chunks[1].previous_chunk_id == parent_chunks[0].chunk_id

    vectors = np.asarray(
        [[0.0, 1.0], [1.0, 0.0], [0.0, 1.0]], dtype=np.float32
    )
    retrieval = HybridRetriever(candidate_k=2).retrieve(
        task_id="q1",
        question="beta",
        temporal_anchor=None,
        chunked=chunked,
        chunk_embeddings=vectors,
        query_embedding=np.asarray([[1.0, 0.0]], dtype=np.float32),
    )

    assert retrieval.pool.candidates[0].memory_id == parent.memory_id
    assert retrieval.pool.candidates[0].source_turn_ids == parent.source_turn_ids
    assert retrieval.highest_chunk_ids[0] == parent_chunks[1].chunk_id
    visible = retrieval.pool.candidates[0].metadata["raw_turn_chunking"]
    assert visible["highest_relevance_chunk_id"] == parent_chunks[1].chunk_id
    assert visible["original_text_hash"]


def test_short_raw_turn_is_preserved_exactly_in_v3():
    bundle = replace(
        _bundle(1), summary=" leading short text ", source_texts=(" leading short text ",)
    )

    chunked = TokenChunker(CharacterTokenizer()).chunk((bundle,))

    assert chunked.chunks[0].text == bundle.summary
    assert chunked.prompt_bundle(0, 0) is bundle


def test_sidecar_priority_and_combine_relation_enter_later_candidate_pool(tmp_path):
    candidates = tuple(
        replace(_bundle(index), retrieval_scores={"rrf": 1.0 / index})
        for index in range(1, 5)
    )
    pool = CandidatePool("q1", candidates, 4, "rrf", "raw")
    sidecar = SidecarStore(tmp_path / "sidecar")
    sidecar.append(
        "RT-D1-1",
        usage_notes=("Use with the fourth memory.",),
        priority_delta=0,
        relations=(MemoryRelation("combine_with", "RT-D1-4", "joint fact"),),
    )

    adjusted = apply_sidecar_adjustments(pool, sidecar, candidate_k=3)

    assert [bundle.memory_id for bundle in adjusted.candidates] == [
        "RT-D1-1",
        "RT-D1-2",
        "RT-D1-4",
    ]
    assert adjusted.candidates[0].usage_notes == ("Use with the fourth memory.",)
    assert adjusted.candidates[0].relations[0].relation_type == "combine_with"
