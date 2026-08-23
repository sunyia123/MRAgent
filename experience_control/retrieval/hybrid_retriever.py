from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, replace
from typing import Sequence

import numpy as np

from adapters.memory.raw_turn_backend import BACKEND_VERSION
from experience_control.core.models import CandidatePool, MemoryBundle
from experience_control.retrieval.token_chunker import ChunkedTurns
from experience_control.storage.sidecar_store import SidecarStore


RETRIEVAL_POLICY = "bge-m3-bm25-time-rrf-raw-turn-chunk-v3"


def _tokens(text: str) -> tuple[str, ...]:
    return tuple(re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", text.casefold()))


def _rank_desc(values: Sequence[float], *, positive_only: bool = False) -> list[int]:
    return [
        index
        for index in sorted(range(len(values)), key=lambda index: (-values[index], index))
        if not positive_only or values[index] > 0
    ]


def _cosine_scores(vectors: np.ndarray, query: np.ndarray) -> np.ndarray:
    query_vector = np.asarray(query, dtype=np.float32).reshape(-1)
    if vectors.ndim != 2 or vectors.shape[1] != query_vector.shape[0]:
        raise ValueError("chunk/query embedding dimensions do not align")
    denominators = np.linalg.norm(vectors, axis=1) * np.linalg.norm(query_vector)
    return np.divide(
        vectors @ query_vector,
        denominators,
        out=np.zeros(len(vectors), dtype=np.float32),
        where=denominators != 0,
    )


def _bm25_scores(question: str, documents: Sequence[str]) -> list[float]:
    tokenized = [_tokens(document) for document in documents]
    query = tuple(sorted(set(_tokens(question))))
    if not query or not tokenized:
        return [0.0] * len(tokenized)
    average_length = sum(len(document) for document in tokenized) / len(tokenized)
    document_frequency = Counter(
        token for document in tokenized for token in set(document)
    )
    scores = []
    for document in tokenized:
        frequencies = Counter(document)
        score = 0.0
        for token in query:
            frequency = frequencies[token]
            if not frequency:
                continue
            frequency_docs = document_frequency[token]
            inverse = math.log(
                1
                + (len(tokenized) - frequency_docs + 0.5)
                / (frequency_docs + 0.5)
            )
            denominator = frequency + 1.5 * (
                1 - 0.75 + 0.75 * len(document) / max(average_length, 1)
            )
            score += inverse * frequency * 2.5 / denominator
        scores.append(score)
    return scores


def _time_scores(
    question: str,
    temporal_anchor: str | None,
    bundles: Sequence[MemoryBundle],
) -> list[float]:
    explicit = set(
        re.findall(
            r"\b(?:19|20)\d{2}(?:[-/.]\d{1,2}(?:[-/.]\d{1,2})?)?\b",
            question,
        )
    )
    if temporal_anchor and re.search(
        r"\b(?:today|current|now)\b|今天|当前|现在", question, re.IGNORECASE
    ):
        explicit.add(str(temporal_anchor).split(" ", 1)[0])
    return [
        float(sum(token in (bundle.timestamp or "") for token in explicit))
        for bundle in bundles
    ]


@dataclass(frozen=True)
class HybridRetrievalResult:
    pool: CandidatePool
    prompt_bundles: tuple[MemoryBundle, ...]
    ranked_bundles: tuple[MemoryBundle, ...]
    highest_chunk_ids: tuple[str, ...]
    parent_vector_scores: tuple[float, ...]
    parent_bm25_scores: tuple[float, ...]


class HybridRetriever:
    def __init__(self, *, candidate_k: int = 12, rrf_k: int = 60):
        if candidate_k <= 0 or rrf_k <= 0:
            raise ValueError("candidate_k and rrf_k must be positive")
        self.candidate_k = candidate_k
        self.rrf_k = rrf_k

    def retrieve(
        self,
        *,
        task_id: str,
        question: str,
        temporal_anchor: str | None,
        chunked: ChunkedTurns,
        chunk_embeddings: np.ndarray,
        query_embedding: np.ndarray,
    ) -> HybridRetrievalResult:
        if not chunked.bundles or len(chunk_embeddings) != len(chunked.chunks):
            raise ValueError("formal retrieval requires aligned parent turns and chunks")
        vector_by_chunk = _cosine_scores(chunk_embeddings, query_embedding)
        bm25_by_chunk = _bm25_scores(
            question, [chunk.text for chunk in chunked.chunks]
        )

        parent_vector = []
        parent_bm25 = []
        prompt_bundles = []
        highest_chunk_ids = []
        chunk_indexes_by_parent: dict[int, list[int]] = {}
        for chunk_index, chunk in enumerate(chunked.chunks):
            chunk_indexes_by_parent.setdefault(chunk.parent_index, []).append(
                chunk_index
            )
        for parent_index in range(len(chunked.bundles)):
            chunks = chunked.chunks_for_parent(parent_index)
            indexes = chunk_indexes_by_parent[parent_index]
            best_index = max(
                indexes,
                key=lambda index: (
                    float(vector_by_chunk[index]),
                    float(bm25_by_chunk[index]),
                    -chunked.chunks[index].chunk_index,
                ),
            )
            best_chunk = chunked.chunks[best_index]
            parent_vector.append(float(vector_by_chunk[best_index]))
            parent_bm25.append(max(float(bm25_by_chunk[index]) for index in indexes))
            prompt_bundles.append(
                chunked.prompt_bundle(parent_index, best_chunk.chunk_index)
            )
            highest_chunk_ids.append(best_chunk.chunk_id)

        time_scores = _time_scores(
            question, temporal_anchor, chunked.bundles
        )
        routes = {
            "vector": _rank_desc(parent_vector),
            "bm25": _rank_desc(parent_bm25, positive_only=True),
            "time": _rank_desc(time_scores, positive_only=True),
        }
        route_ranks = {
            name: {index: rank for rank, index in enumerate(order, start=1)}
            for name, order in routes.items()
        }
        rrf_scores = [0.0] * len(chunked.bundles)
        for ranks in route_ranks.values():
            for index, rank in ranks.items():
                rrf_scores[index] += 1.0 / (self.rrf_k + rank)
        full_order = sorted(
            range(len(chunked.bundles)),
            key=lambda index: (-rrf_scores[index], index),
        )
        ranked_bundles = []
        for index in full_order:
            scores = {
                "vector": parent_vector[index],
                "bm25": parent_bm25[index],
                "time": time_scores[index],
                "rrf": rrf_scores[index],
            }
            for route, ranks in route_ranks.items():
                if index in ranks:
                    scores[f"{route}_rank"] = float(ranks[index])
            ranked_bundles.append(
                replace(prompt_bundles[index], retrieval_scores=scores)
            )
        candidates = ranked_bundles[: self.candidate_k]
        pool = CandidatePool(
            task_id=task_id,
            candidates=tuple(candidates),
            candidate_k=self.candidate_k,
            retrieval_policy=RETRIEVAL_POLICY,
            source_commit=BACKEND_VERSION,
        )
        return HybridRetrievalResult(
            pool=pool,
            prompt_bundles=tuple(prompt_bundles),
            ranked_bundles=tuple(ranked_bundles),
            highest_chunk_ids=tuple(highest_chunk_ids),
            parent_vector_scores=tuple(parent_vector),
            parent_bm25_scores=tuple(parent_bm25),
        )


def apply_sidecar_adjustments(
    pool: CandidatePool,
    store: SidecarStore,
    *,
    candidate_k: int = 12,
    priority_step: float = 0.0001,
) -> CandidatePool:
    """Apply bounded usage metadata after retrieval and expand combine links."""

    if candidate_k <= 0 or priority_step < 0:
        raise ValueError("sidecar candidate parameters are invalid")
    enriched = []
    for bundle in pool.candidates:
        snapshot = store.get(bundle.memory_id)
        prefer_bonus = priority_step if any(
            relation.relation_type == "prefer_over"
            for relation in snapshot.relations
        ) else 0.0
        adjusted_score = float(bundle.retrieval_scores.get("rrf", 0.0)) + (
            snapshot.priority_delta * priority_step
        ) + prefer_bonus
        enriched.append(
            replace(
                bundle,
                usage_notes=snapshot.usage_notes,
                relations=snapshot.relations,
                retrieval_scores={
                    **bundle.retrieval_scores,
                    "sidecar_adjusted_rrf": adjusted_score,
                },
                metadata={
                    **bundle.metadata,
                    "sidecar_version": snapshot.version,
                    "priority_delta": snapshot.priority_delta,
                },
            )
        )
    ranked = sorted(
        enumerate(enriched),
        key=lambda value: (
            -float(value[1].retrieval_scores["sidecar_adjusted_rrf"]),
            value[0],
        ),
    )
    selected = [bundle for _, bundle in ranked[:candidate_k]]
    by_id = {bundle.memory_id: bundle for _, bundle in ranked}
    expansion_ids = []
    for bundle in tuple(selected):
        for relation in bundle.relations:
            if (
                relation.relation_type == "combine_with"
                and relation.target_memory_id in by_id
                and relation.target_memory_id
                not in {value.memory_id for value in selected}
            ):
                expansion_ids.append(relation.target_memory_id)
    for memory_id in dict.fromkeys(expansion_ids):
        if len(selected) >= candidate_k:
            selected.pop()
        selected.append(by_id[memory_id])
    return CandidatePool(
        task_id=pool.task_id,
        candidates=tuple(selected),
        candidate_k=candidate_k,
        retrieval_policy=f"{pool.retrieval_policy}+sidecar-v1",
        source_commit=pool.source_commit,
    )


__all__ = [
    "HybridRetrievalResult",
    "HybridRetriever",
    "RETRIEVAL_POLICY",
    "apply_sidecar_adjustments",
]
