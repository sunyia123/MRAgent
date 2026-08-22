import numpy as np

from adapters.memory.raw_turn_backend import RawTurnMemoryBackend
from experience_control.core.models import OnlineTask
from experience_control.retrieval.embedding_cache import EmbeddingCache
from experience_control.retrieval.hybrid_turn_retriever import HybridTurnRetriever


def task():
    return OnlineTask(
        task_id="q:1",
        conversation_id="conversation",
        question="What happened in 2024?",
        temporal_anchor="2025-01-01",
        sessions=(
            {
                "session_id": "official-a",
                "session_index": 1,
                "date": "2023-04-01",
                "turns": (
                    {"turn_id": "D1:1", "role": "user", "content": "alpha plan"},
                    {
                        "turn_id": "D1:2",
                        "role": "assistant",
                        "content": "alpha was postponed",
                    },
                ),
            },
            {
                "session_id": "official-b",
                "session_index": 2,
                "date": "2024-05-03",
                "turns": (
                    {"turn_id": "D2:1", "role": "user", "content": "beta happened"},
                ),
            },
        ),
    )


def test_raw_turn_backend_preserves_role_time_and_provenance():
    bundles = RawTurnMemoryBackend().build(task())

    assert [bundle.memory_id for bundle in bundles] == [
        "RT-D1-1",
        "RT-D1-2",
        "RT-D2-1",
    ]
    assert bundles[1].summary == "alpha was postponed"
    assert bundles[1].metadata["role"] == "assistant"
    assert bundles[1].timestamp == "2023-04-01"
    assert bundles[1].source_session_ids == ("D1",)
    assert bundles[1].source_turn_ids == ("D1:2",)
    assert bundles[1].metadata["official_session_id"] == "official-a"


def test_embedding_cache_batches_all_turns_and_reuses_content_keys(tmp_path):
    bundles = RawTurnMemoryBackend().build(task())
    calls = []

    def embedder(texts):
        calls.append(tuple(texts))
        return [[float(index + 1), 1.0] for index in range(len(texts))]

    cache = EmbeddingCache(tmp_path)
    first_turns = cache.turns(bundles, model="BAAI/bge-m3", embedder=embedder)
    first_query = cache.query(
        "q:1", task().question, model="BAAI/bge-m3", embedder=embedder
    )
    second_turns = cache.turns(bundles, model="BAAI/bge-m3", embedder=embedder)
    second_query = cache.query(
        "q:1", task().question, model="BAAI/bge-m3", embedder=embedder
    )

    assert calls == [
        tuple(bundle.summary for bundle in bundles),
        (task().question,),
    ]
    assert first_turns.cache_hit is False
    assert first_query.cache_hit is False
    assert second_turns.cache_hit is True
    assert second_query.cache_hit is True
    assert np.array_equal(first_turns.vectors, second_turns.vectors)


def test_hybrid_retriever_uses_vector_bm25_time_rrf():
    bundles = RawTurnMemoryBackend().build(task())
    pool = HybridTurnRetriever(candidate_k=3, rrf_k=60).retrieve(
        task_id="q:1",
        question=task().question,
        temporal_anchor=task().temporal_anchor,
        bundles=bundles,
        turn_embeddings=np.asarray(
            [[1.0, 0.0], [0.8, 0.2], [0.0, 1.0]], dtype=np.float32
        ),
        query_embedding=np.asarray([[0.0, 1.0]], dtype=np.float32),
    )

    assert pool.retrieval_policy == "bge-m3-bm25-time-rrf-v1"
    assert pool.candidates[0].memory_id == "RT-D2-1"
    assert pool.candidates[0].retrieval_scores["vector_rank"] == 1.0
    assert pool.candidates[0].retrieval_scores["time_rank"] == 1.0
    assert "rrf" in pool.candidates[0].retrieval_scores
