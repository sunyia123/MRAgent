from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Callable, Sequence

import numpy as np

from adapters.memory.raw_turn_backend import RawTurnMemoryBackend
from experience_control.core.models import MemoryBundle


Embedder = Callable[[Sequence[str]], Sequence[Sequence[float]]]


@dataclass(frozen=True)
class EmbeddingCacheResult:
    vectors: np.ndarray
    cache_key: str
    cache_hit: bool


class EmbeddingCache:
    """Content-addressed turn/query embedding cache shared across Git commits."""

    def __init__(self, root: str | Path):
        self.root = Path(root)

    @staticmethod
    def _model_key(model: str) -> str:
        return hashlib.sha256(model.encode("utf-8")).hexdigest()[:16]

    @staticmethod
    def _write_array(path: Path, vectors: np.ndarray) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile("wb", dir=path.parent, delete=False) as temporary:
            np.save(temporary, vectors, allow_pickle=False)
            temporary_path = Path(temporary.name)
        os.replace(temporary_path, path)

    @staticmethod
    def _load_array(path: Path, expected_rows: int) -> np.ndarray:
        vectors = np.load(path, allow_pickle=False)
        if vectors.ndim != 2 or vectors.shape[0] != expected_rows:
            raise ValueError(f"embedding cache shape mismatch: {path}")
        return np.asarray(vectors, dtype=np.float32)

    def turns(
        self,
        bundles: Sequence[MemoryBundle],
        *,
        model: str,
        embedder: Embedder,
    ) -> EmbeddingCacheResult:
        history_hash = RawTurnMemoryBackend.history_hash(bundles)
        key = f"{history_hash}/{model}"
        path = self.root / "turn_embeddings" / self._model_key(model) / f"{history_hash}.npy"
        if path.is_file():
            return EmbeddingCacheResult(
                self._load_array(path, len(bundles)), key, True
            )
        values = np.asarray(embedder([bundle.summary for bundle in bundles]), dtype=np.float32)
        if values.ndim != 2 or values.shape[0] != len(bundles):
            raise ValueError("turn embedder returned a misaligned matrix")
        self._write_array(path, values)
        return EmbeddingCacheResult(values, key, False)

    def query(
        self,
        task_id: str,
        question: str,
        *,
        model: str,
        embedder: Embedder,
    ) -> EmbeddingCacheResult:
        question_hash = hashlib.sha256(question.encode("utf-8")).hexdigest()
        key = f"{task_id}/{question_hash}/{model}"
        task_key = hashlib.sha256(task_id.encode("utf-8")).hexdigest()[:16]
        path = (
            self.root
            / "query_embeddings"
            / self._model_key(model)
            / task_key
            / f"{question_hash}.npy"
        )
        if path.is_file():
            return EmbeddingCacheResult(self._load_array(path, 1), key, True)
        values = np.asarray(embedder([question]), dtype=np.float32)
        if values.ndim != 2 or values.shape[0] != 1:
            raise ValueError("query embedder must return exactly one vector")
        self._write_array(path, values)
        return EmbeddingCacheResult(values, key, False)
