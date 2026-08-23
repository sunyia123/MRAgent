from __future__ import annotations

from experience_control.retrieval.raw_turn_chunker import (
    ChunkedRawTurns,
    OffsetTokenizer,
    RawTurnChunk,
    RawTurnChunker,
)


PREPROCESSING_VERSION = "raw-turn-chunk-v3"
MAX_CHUNK_TOKENS = 512
CHUNK_OVERLAP_TOKENS = 64
PREFER_SENTENCE_BOUNDARY = True


class TokenChunker(RawTurnChunker):
    """BGE-M3 token-aware raw-turn chunker used by formal set selection."""

    def __init__(self, tokenizer: OffsetTokenizer):
        super().__init__(
            tokenizer,
            max_tokens=MAX_CHUNK_TOKENS,
            overlap_tokens=CHUNK_OVERLAP_TOKENS,
            preprocessing_version=PREPROCESSING_VERSION,
            prefer_sentence_boundary=PREFER_SENTENCE_BOUNDARY,
        )


TokenChunk = RawTurnChunk
ChunkedTurns = ChunkedRawTurns


__all__ = [
    "CHUNK_OVERLAP_TOKENS",
    "MAX_CHUNK_TOKENS",
    "PREFER_SENTENCE_BOUNDARY",
    "PREPROCESSING_VERSION",
    "ChunkedTurns",
    "TokenChunk",
    "TokenChunker",
]
