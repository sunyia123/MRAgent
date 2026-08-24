import hashlib
from dataclasses import replace

import numpy as np

from adapters.memory.raw_turn_backend import RawTurnMemoryBackend
from experience_control.core.models import OnlineTask
from experience_control.retrieval.embedding_cache import EmbeddingCache
from experience_control.retrieval.hybrid_turn_retriever import HybridTurnRetriever
from experience_control.retrieval.raw_turn_chunker import RawTurnChunker


class CharacterTokenizer:
    def __call__(self, text, *, add_special_tokens, return_offsets_mapping):
        return {
            "input_ids": list(range(len(text))),
            "offset_mapping": [(index, index + 1) for index in range(len(text))],
        }


class TrimmedOffsetTokenizer:
    def __call__(self, text, *, add_special_tokens, return_offsets_mapping):
        return {
            "input_ids": [1],
            "offset_mapping": [(1, len(text) - 1)],
        }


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


def test_raw_turn_chunk_v2_preserves_short_text_and_overlaps_long_text():
    bundles = RawTurnMemoryBackend().build(task())
    long_bundle = replace(
        bundles[0], summary="abcdefghij", source_texts=("abcdefghij",)
    )
    short_bundle = replace(bundles[1], summary="xyz", source_texts=("xyz",))
    chunked = RawTurnChunker(
        CharacterTokenizer(), max_tokens=6, overlap_tokens=2
    ).chunk((long_bundle, short_bundle))

    first = chunked.chunks_for_parent(0)
    second = chunked.chunks_for_parent(1)
    assert [(chunk.text, chunk.token_start, chunk.token_end) for chunk in first] == [
        ("abcdef", 0, 6),
        ("efghij", 4, 10),
    ]
    assert second[0].text == short_bundle.summary
    assert chunked.prompt_bundle(1, 0) is short_bundle
    provenance = chunked.provenance()["parents"][0]
    assert provenance["original_full_text"] == "abcdefghij"
    assert provenance["chunk_count"] == 2


def test_raw_turn_chunk_v2_keeps_short_text_byte_for_byte():
    bundle = replace(
        RawTurnMemoryBackend().build(task())[0],
        summary=" leading and trailing ",
        source_texts=(" leading and trailing ",),
    )

    chunk = RawTurnChunker(TrimmedOffsetTokenizer()).chunk((bundle,)).chunks[0]

    assert chunk.text == bundle.summary
    assert (chunk.char_start, chunk.char_end) == (0, len(bundle.summary))


def test_raw_turn_chunker_skips_empty_turns_and_records_provenance():
    bundles = RawTurnMemoryBackend().build(task())[:2]
    empty = replace(bundles[0], summary="  \n", source_texts=("  \n",))

    chunked = RawTurnChunker(CharacterTokenizer()).chunk((empty, bundles[1]))

    assert chunked.bundles == (bundles[1],)
    assert {chunk.parent_memory_id for chunk in chunked.chunks} == {
        bundles[1].memory_id
    }
    skipped = chunked.provenance()["skipped_parents"]
    assert skipped == [
        {
            "memory_id": empty.memory_id,
            "source_session_ids": list(empty.source_session_ids),
            "source_turn_ids": list(empty.source_turn_ids),
            "original_full_text": empty.summary,
            "original_text_hash": hashlib.sha256(
                empty.summary.encode("utf-8")
            ).hexdigest(),
            "status": "skipped_empty_turn",
            "reason": "empty_or_whitespace_content",
        }
    ]


def test_parent_vector_score_is_max_chunk_and_evidence_stays_on_parent_turn():
    bundles = RawTurnMemoryBackend().build(task())[:2]
    long_bundle = replace(
        bundles[0], summary="abcdefghij", source_texts=("abcdefghij",)
    )
    short_bundle = replace(bundles[1], summary="xyz", source_texts=("xyz",))
    chunked = RawTurnChunker(
        CharacterTokenizer(), max_tokens=6, overlap_tokens=2
    ).chunk((long_bundle, short_bundle))
    scores, visible, highest = chunked.aggregate_embeddings(
        np.asarray([[0.0, 1.0], [1.0, 0.0], [0.2, 0.8]], dtype=np.float32),
        np.asarray([[1.0, 0.0]], dtype=np.float32),
    )

    assert scores[0] == 1.0
    assert highest[0].endswith("chunk-2")
    assert visible[0].memory_id == long_bundle.memory_id
    assert visible[0].source_turn_ids == long_bundle.source_turn_ids
    assert len(visible[0].source_texts) == 2
    assert visible[0].metadata["raw_turn_chunking"]["parent_memory_id"] == long_bundle.memory_id


def test_text_cache_saves_each_successful_batch_before_later_failure(tmp_path):
    cache = EmbeddingCache(tmp_path)
    calls = []

    def flaky(texts):
        calls.append(tuple(texts))
        if len(calls) == 2:
            raise RuntimeError("later batch failed")
        return [[float(len(text)), 1.0] for text in texts]

    try:
        cache.texts(
            ("alpha", "beta", "gamma"),
            model="BAAI/bge-m3",
            preprocessing_version="raw-turn-chunk-v2",
            embedder=flaky,
            batch_size=2,
        )
    except RuntimeError as error:
        assert "later batch failed" in str(error)
    else:
        raise AssertionError("later failed batch unexpectedly succeeded")

    resumed_calls = []

    def resumed(texts):
        resumed_calls.append(tuple(texts))
        return [[float(len(text)), 1.0] for text in texts]

    result = cache.texts(
        ("alpha", "beta", "gamma"),
        model="BAAI/bge-m3",
        preprocessing_version="raw-turn-chunk-v2",
        embedder=resumed,
        batch_size=2,
    )

    assert resumed_calls == [("gamma",)]
    assert result.cache_hits == (True, True, False)


def test_text_cache_never_overwrites_first_successful_content_value(tmp_path):
    cache = EmbeddingCache(tmp_path)
    cache.seed_text(
        "same text",
        [1.0, 2.0],
        model="BAAI/bge-m3",
        preprocessing_version="raw-turn-chunk-v2",
    )
    cache.seed_text(
        "same text",
        [1.0001, 2.0],
        model="BAAI/bge-m3",
        preprocessing_version="raw-turn-chunk-v2",
    )

    result = cache.texts(
        ("same text",),
        model="BAAI/bge-m3",
        preprocessing_version="raw-turn-chunk-v2",
        embedder=lambda texts: (_ for _ in ()).throw(
            AssertionError("cached text was embedded again")
        ),
    )

    assert result.cache_hits == (True,)
    assert np.array_equal(result.vectors, np.asarray([[1.0, 2.0]], dtype=np.float32))
