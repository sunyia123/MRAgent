from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import replace
from typing import Sequence

import numpy as np

from adapters.memory.raw_turn_backend import BACKEND_VERSION
from experience_control.core.models import CandidatePool, MemoryBundle


RETRIEVAL_POLICY = "bge-m3-bm25-time-rrf-v1"
CHUNKED_RETRIEVAL_POLICY = f"{RETRIEVAL_POLICY}+raw-turn-chunk-v2"


def _tokens(text: str) -> tuple[str, ...]:
    return tuple(re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", text.casefold()))


def _rank_desc(values: Sequence[float], *, positive_only: bool = False) -> list[int]:
    return [
        index
        for index in sorted(range(len(values)), key=lambda i: (-values[i], i))
        if not positive_only or values[index] > 0
    ]


class HybridTurnRetriever:
    def __init__(self, *, candidate_k: int = 12, rrf_k: int = 60):
        if candidate_k <= 0 or rrf_k <= 0:
            raise ValueError("candidate_k and rrf_k must be positive")
        self.candidate_k = candidate_k
        self.rrf_k = rrf_k

    @staticmethod
    def _vector_scores(turns: np.ndarray, query: np.ndarray) -> list[float]:
        if turns.ndim != 2 or query.shape not in {(turns.shape[1],), (1, turns.shape[1])}:
            raise ValueError("turn/query embedding dimensions do not align")
        query_vector = query.reshape(-1)
        turn_norms = np.linalg.norm(turns, axis=1)
        query_norm = np.linalg.norm(query_vector)
        denominators = turn_norms * query_norm
        scores = np.divide(
            turns @ query_vector,
            denominators,
            out=np.zeros(len(turns), dtype=np.float32),
            where=denominators != 0,
        )
        return [float(value) for value in scores]

    @staticmethod
    def _bm25_scores(question: str, bundles: Sequence[MemoryBundle]) -> list[float]:
        documents = [_tokens(bundle.summary) for bundle in bundles]
        query = tuple(sorted(set(_tokens(question))))
        if not query or not documents:
            return [0.0] * len(documents)
        average_length = sum(len(document) for document in documents) / len(documents)
        document_frequency = Counter(
            token for document in documents for token in set(document)
        )
        scores = []
        for document in documents:
            frequencies = Counter(document)
            score = 0.0
            for token in query:
                frequency = frequencies[token]
                if not frequency:
                    continue
                frequency_docs = document_frequency[token]
                inverse = math.log(
                    1 + (len(documents) - frequency_docs + 0.5) / (frequency_docs + 0.5)
                )
                denominator = frequency + 1.5 * (
                    1 - 0.75 + 0.75 * len(document) / max(average_length, 1)
                )
                score += inverse * frequency * 2.5 / denominator
            scores.append(score)
        return scores

    @staticmethod
    def _time_scores(
        question: str, temporal_anchor: str | None, bundles: Sequence[MemoryBundle]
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
        if not explicit:
            return [0.0] * len(bundles)
        return [
            float(sum(token in (bundle.timestamp or "") for token in explicit))
            for bundle in bundles
        ]

    def retrieve(
        self,
        *,
        task_id: str,
        question: str,
        temporal_anchor: str | None,
        bundles: Sequence[MemoryBundle],
        turn_embeddings: np.ndarray | None,
        query_embedding: np.ndarray,
        vector_scores: Sequence[float] | None = None,
        prompt_bundles: Sequence[MemoryBundle] | None = None,
        retrieval_policy: str = RETRIEVAL_POLICY,
    ) -> CandidatePool:
        if not bundles:
            raise ValueError("raw-turn retrieval requires at least one bundle")
        if vector_scores is None:
            if turn_embeddings is None or turn_embeddings.shape[0] != len(bundles):
                raise ValueError("turn embeddings do not align with raw-turn bundles")
            vector = self._vector_scores(turn_embeddings, query_embedding)
        else:
            if len(vector_scores) != len(bundles):
                raise ValueError("vector scores do not align with raw-turn bundles")
            vector = [float(value) for value in vector_scores]
        visible = tuple(prompt_bundles or bundles)
        if len(visible) != len(bundles):
            raise ValueError("prompt bundles do not align with raw-turn bundles")
        bm25 = self._bm25_scores(question, bundles)
        time = self._time_scores(question, temporal_anchor, bundles)
        routes = {
            "vector": _rank_desc(vector),
            "bm25": _rank_desc(bm25, positive_only=True),
            "time": _rank_desc(time, positive_only=True),
        }
        ranks = {
            route: {bundle_index: rank for rank, bundle_index in enumerate(order, 1)}
            for route, order in routes.items()
        }
        rrf = [
            sum(
                1.0 / (self.rrf_k + route_ranks[index])
                for route_ranks in ranks.values()
                if index in route_ranks
            )
            for index in range(len(bundles))
        ]
        fused_order = sorted(range(len(bundles)), key=lambda i: (-rrf[i], i))
        top_indices = fused_order[: self.candidate_k]
        order = sorted(
            top_indices,
            key=lambda i: (
                -int(bundles[i].metadata.get("priority_delta", 0)),
                -rrf[i],
                i,
            ),
        )
        candidates = []
        for index in order:
            scores = {
                "rrf": rrf[index],
                "vector": vector[index],
                "bm25": bm25[index],
                "time": time[index],
                "sidecar_priority": float(
                    bundles[index].metadata.get("priority_delta", 0)
                ),
            }
            for route, route_ranks in ranks.items():
                if index in route_ranks:
                    scores[f"{route}_rank"] = float(route_ranks[index])
            candidates.append(replace(visible[index], retrieval_scores=scores))
        return CandidatePool(
            task_id=task_id,
            candidates=tuple(candidates),
            candidate_k=self.candidate_k,
            retrieval_policy=retrieval_policy,
            source_commit=BACKEND_VERSION,
        )
