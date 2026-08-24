from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, replace
from typing import Any, Mapping, Protocol, Sequence

import numpy as np

from experience_control.core.models import MemoryBundle


PREPROCESSING_VERSION = "raw-turn-chunk-v2"
MAX_CHUNK_TOKENS = 6144
CHUNK_OVERLAP_TOKENS = 256


class OffsetTokenizer(Protocol):
    def __call__(
        self,
        text: str,
        *,
        add_special_tokens: bool,
        return_offsets_mapping: bool,
    ) -> Mapping[str, Any]: ...


@dataclass(frozen=True)
class RawTurnChunk:
    chunk_id: str
    parent_memory_id: str
    parent_index: int
    chunk_index: int
    chunk_count: int
    previous_chunk_id: str | None
    next_chunk_id: str | None
    text: str
    text_hash: str
    token_start: int
    token_end: int
    char_start: int
    char_end: int

    def provenance(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "chunk_index": self.chunk_index,
            "chunk_count": self.chunk_count,
            "previous_chunk_id": self.previous_chunk_id,
            "next_chunk_id": self.next_chunk_id,
            "text_hash": self.text_hash,
            "token_start": self.token_start,
            "token_end": self.token_end,
            "char_start": self.char_start,
            "char_end": self.char_end,
        }


@dataclass(frozen=True)
class ChunkedRawTurns:
    bundles: tuple[MemoryBundle, ...]
    chunks: tuple[RawTurnChunk, ...]
    skipped_bundles: tuple[MemoryBundle, ...] = ()
    preprocessing_version: str = PREPROCESSING_VERSION
    max_chunk_tokens: int = MAX_CHUNK_TOKENS
    overlap_tokens: int = CHUNK_OVERLAP_TOKENS
    prefer_sentence_boundary: bool = False

    def chunks_for_parent(self, parent_index: int) -> tuple[RawTurnChunk, ...]:
        return tuple(
            chunk for chunk in self.chunks if chunk.parent_index == parent_index
        )

    def provenance(self) -> dict[str, Any]:
        parents = []
        for index, bundle in enumerate(self.bundles):
            chunks = self.chunks_for_parent(index)
            parents.append(
                {
                    "memory_id": bundle.memory_id,
                    "source_session_ids": list(bundle.source_session_ids),
                    "source_turn_ids": list(bundle.source_turn_ids),
                    "original_full_text": bundle.summary,
                    "original_text_hash": hashlib.sha256(
                        bundle.summary.encode("utf-8")
                    ).hexdigest(),
                    "token_count": chunks[-1].token_end if len(chunks) == 1 else max(
                        chunk.token_end for chunk in chunks
                    ),
                    "chunk_count": len(chunks),
                    "chunks": [chunk.provenance() for chunk in chunks],
                }
            )
        return {
            "preprocessing_version": self.preprocessing_version,
            "max_chunk_tokens": self.max_chunk_tokens,
            "overlap_tokens": self.overlap_tokens,
            "prefer_sentence_boundary": self.prefer_sentence_boundary,
            "parents": parents,
            "skipped_parents": [
                {
                    "memory_id": bundle.memory_id,
                    "source_session_ids": list(bundle.source_session_ids),
                    "source_turn_ids": list(bundle.source_turn_ids),
                    "original_full_text": bundle.summary,
                    "original_text_hash": hashlib.sha256(
                        bundle.summary.encode("utf-8")
                    ).hexdigest(),
                    "status": "skipped_empty_turn",
                    "reason": "empty_or_whitespace_content",
                }
                for bundle in self.skipped_bundles
            ],
        }

    def prompt_bundle(
        self, parent_index: int, highest_chunk_index: int
    ) -> MemoryBundle:
        parent = self.bundles[parent_index]
        chunks = self.chunks_for_parent(parent_index)
        if len(chunks) == 1:
            return parent
        visible_indices = tuple(
            index
            for index in (
                highest_chunk_index - 1,
                highest_chunk_index,
                highest_chunk_index + 1,
            )
            if 0 <= index < len(chunks)
        )
        visible = tuple(chunks[index] for index in visible_indices)
        rendered = tuple(
            (
                f"[chunk {chunk.chunk_index + 1}/{chunk.chunk_count}; "
                f"tokens {chunk.token_start}:{chunk.token_end}]\n{chunk.text}"
            )
            for chunk in visible
        )
        chunk_metadata = {
            "preprocessing_version": self.preprocessing_version,
            "parent_memory_id": parent.memory_id,
            "original_text_hash": hashlib.sha256(
                parent.summary.encode("utf-8")
            ).hexdigest(),
            "highest_relevance_chunk_id": chunks[highest_chunk_index].chunk_id,
            "prompt_chunk_ids": [chunk.chunk_id for chunk in visible],
            "chunk_offsets": [chunk.provenance() for chunk in chunks],
        }
        return replace(
            parent,
            summary="\n\n".join(rendered),
            source_texts=rendered,
            metadata={**parent.metadata, "raw_turn_chunking": chunk_metadata},
        )

    def aggregate_embeddings(
        self, chunk_embeddings: np.ndarray, query_embedding: np.ndarray
    ) -> tuple[tuple[float, ...], tuple[MemoryBundle, ...], tuple[str, ...]]:
        if chunk_embeddings.ndim != 2 or chunk_embeddings.shape[0] != len(self.chunks):
            raise ValueError("chunk embeddings do not align with raw-turn chunks")
        query = np.asarray(query_embedding, dtype=np.float32).reshape(-1)
        if chunk_embeddings.shape[1] != query.shape[0]:
            raise ValueError("chunk/query embedding dimensions do not align")
        norms = np.linalg.norm(chunk_embeddings, axis=1) * np.linalg.norm(query)
        scores = np.divide(
            chunk_embeddings @ query,
            norms,
            out=np.zeros(len(self.chunks), dtype=np.float32),
            where=norms != 0,
        )
        score_by_chunk_id = {
            chunk.chunk_id: float(score)
            for chunk, score in zip(self.chunks, scores, strict=True)
        }
        parent_scores = []
        prompt_bundles = []
        highest_chunk_ids = []
        for parent_index in range(len(self.bundles)):
            chunks = self.chunks_for_parent(parent_index)
            best = max(
                chunks,
                key=lambda chunk: (
                    score_by_chunk_id[chunk.chunk_id],
                    -chunk.chunk_index,
                ),
            )
            parent_scores.append(score_by_chunk_id[best.chunk_id])
            prompt_bundles.append(
                self.prompt_bundle(parent_index, best.chunk_index)
            )
            highest_chunk_ids.append(best.chunk_id)
        return (
            tuple(parent_scores),
            tuple(prompt_bundles),
            tuple(highest_chunk_ids),
        )


class RawTurnChunker:
    def __init__(
        self,
        tokenizer: OffsetTokenizer,
        *,
        max_tokens: int = MAX_CHUNK_TOKENS,
        overlap_tokens: int = CHUNK_OVERLAP_TOKENS,
        preprocessing_version: str = PREPROCESSING_VERSION,
        prefer_sentence_boundary: bool = False,
    ):
        if max_tokens <= 0 or not 0 <= overlap_tokens < max_tokens:
            raise ValueError("chunk token limits are invalid")
        self.tokenizer = tokenizer
        self.max_tokens = max_tokens
        self.overlap_tokens = overlap_tokens
        self.preprocessing_version = preprocessing_version
        self.prefer_sentence_boundary = prefer_sentence_boundary

    @staticmethod
    def _sentence_boundary_end(
        text: str,
        offsets: Sequence[tuple[int, int]],
        start: int,
        target_end: int,
        overlap_tokens: int,
    ) -> int:
        minimum_end = start + overlap_tokens + 1
        search_start = max(minimum_end, target_end - 64)
        for token_end in range(target_end, search_start - 1, -1):
            char_end = int(offsets[token_end - 1][1])
            if re.search(r"[.!?。！？；;\n]\s*$", text[:char_end]):
                return token_end
        return target_end

    def _chunks(self, bundle: MemoryBundle, parent_index: int) -> list[RawTurnChunk]:
        encoded = self.tokenizer(
            bundle.summary,
            add_special_tokens=False,
            return_offsets_mapping=True,
        )
        token_ids = list(encoded["input_ids"])
        offsets = [tuple(value) for value in encoded["offset_mapping"]]
        if len(token_ids) != len(offsets):
            raise ValueError("BGE-M3 tokenizer returned misaligned offsets")
        if not token_ids:
            raise ValueError(f"raw turn is empty after tokenization: {bundle.memory_id}")
        windows = []
        start = 0
        while start < len(token_ids):
            end = min(start + self.max_tokens, len(token_ids))
            if self.prefer_sentence_boundary and end < len(token_ids):
                end = self._sentence_boundary_end(
                    bundle.summary,
                    offsets,
                    start,
                    end,
                    self.overlap_tokens,
                )
            windows.append((start, end))
            if end == len(token_ids):
                break
            start = end - self.overlap_tokens
        values = []
        for chunk_index, (token_start, token_end) in enumerate(windows):
            char_start = (
                0 if token_start == 0 else int(offsets[token_start][0])
            )
            char_end = (
                len(bundle.summary)
                if token_end == len(token_ids)
                else int(offsets[token_end - 1][1])
            )
            text = bundle.summary[char_start:char_end]
            values.append(
                RawTurnChunk(
                    chunk_id=f"{bundle.memory_id}#chunk-{chunk_index + 1}",
                    parent_memory_id=bundle.memory_id,
                    parent_index=parent_index,
                    chunk_index=chunk_index,
                    chunk_count=len(windows),
                    previous_chunk_id=(
                        None
                        if chunk_index == 0
                        else f"{bundle.memory_id}#chunk-{chunk_index}"
                    ),
                    next_chunk_id=(
                        None
                        if chunk_index + 1 == len(windows)
                        else f"{bundle.memory_id}#chunk-{chunk_index + 2}"
                    ),
                    text=text,
                    text_hash=hashlib.sha256(text.encode("utf-8")).hexdigest(),
                    token_start=token_start,
                    token_end=token_end,
                    char_start=char_start,
                    char_end=char_end,
                )
            )
        return values

    def chunk(self, bundles: Sequence[MemoryBundle]) -> ChunkedRawTurns:
        retained = []
        skipped = []
        values = []
        for bundle in bundles:
            if not bundle.summary.strip():
                skipped.append(bundle)
                continue
            parent_index = len(retained)
            retained.append(bundle)
            values.extend(self._chunks(bundle, parent_index))
        return ChunkedRawTurns(
            tuple(retained),
            tuple(values),
            tuple(skipped),
            preprocessing_version=self.preprocessing_version,
            max_chunk_tokens=self.max_tokens,
            overlap_tokens=self.overlap_tokens,
            prefer_sentence_boundary=self.prefer_sentence_boundary,
        )
