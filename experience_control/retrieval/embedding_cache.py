from __future__ import annotations

import hashlib
import os
import unicodedata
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


@dataclass(frozen=True)
class TextEmbeddingCacheResult:
    vectors: np.ndarray
    cache_keys: tuple[str, ...]
    cache_hits: tuple[bool, ...]

    @property
    def cache_hit(self) -> bool:
        return all(self.cache_hits)


class EmbeddingCache:
    """Content-addressed turn/query embedding cache shared across Git commits."""

    def __init__(self, root: str | Path):
        self.root = Path(root)

    @staticmethod
    def _model_key(model: str) -> str:
        return hashlib.sha256(model.encode("utf-8")).hexdigest()[:16]

    @staticmethod
    def _version_key(version: str) -> str:
        return hashlib.sha256(version.encode("utf-8")).hexdigest()[:16]

    @staticmethod
    def normalize_text(text: str) -> str:
        return unicodedata.normalize("NFKC", text).replace("\r\n", "\n").replace(
            "\r", "\n"
        )

    def _text_path(
        self, *, model: str, preprocessing_version: str, text_hash: str
    ) -> Path:
        return (
            self.root
            / "text_embeddings"
            / self._model_key(model)
            / self._version_key(preprocessing_version)
            / f"{text_hash}.npy"
        )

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

    def seed_text(
        self,
        text: str,
        vector: Sequence[float] | np.ndarray,
        *,
        model: str,
        preprocessing_version: str,
        normalize: bool = False,
    ) -> str:
        if normalize:
            text = self.normalize_text(text)
        text_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
        path = self._text_path(
            model=model,
            preprocessing_version=preprocessing_version,
            text_hash=text_hash,
        )
        value = np.asarray(vector, dtype=np.float32).reshape(1, -1)
        if path.is_file():
            existing = self._load_array(path, 1)
            if existing.shape[1] != value.shape[1]:
                raise ValueError(f"text embedding cache dimension conflict: {path}")
        else:
            self._write_array(path, value)
        return f"{model}/{preprocessing_version}/{text_hash}"

    def texts(
        self,
        texts: Sequence[str],
        *,
        model: str,
        preprocessing_version: str,
        embedder: Embedder,
        batch_size: int = 96,
        normalize: bool = False,
    ) -> TextEmbeddingCacheResult:
        if batch_size <= 0:
            raise ValueError("batch_size must be positive")
        values: list[np.ndarray | None] = [None] * len(texts)
        keys = []
        hits = []
        missing: dict[str, tuple[str, list[int]]] = {}
        prepared = tuple(
            self.normalize_text(text) if normalize else text for text in texts
        )
        for index, text in enumerate(prepared):
            text_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
            key = f"{model}/{preprocessing_version}/{text_hash}"
            keys.append(key)
            path = self._text_path(
                model=model,
                preprocessing_version=preprocessing_version,
                text_hash=text_hash,
            )
            if path.is_file():
                values[index] = self._load_array(path, 1)[0]
                hits.append(True)
            else:
                text_value, indices = missing.setdefault(text_hash, (text, []))
                if text_value != text:
                    raise ValueError("SHA-256 collision in text embedding cache")
                indices.append(index)
                hits.append(False)

        pending = list(missing.items())
        for start in range(0, len(pending), batch_size):
            batch = pending[start : start + batch_size]
            batch_texts = [value[0] for _, value in batch]
            embedded = np.asarray(embedder(batch_texts), dtype=np.float32)
            if embedded.ndim != 2 or embedded.shape[0] != len(batch):
                raise ValueError("text embedder returned a misaligned matrix")
            for (text_hash, (text, indices)), vector in zip(
                batch, embedded, strict=True
            ):
                self.seed_text(
                    text,
                    vector,
                    model=model,
                    preprocessing_version=preprocessing_version,
                    normalize=False,
                )
                for index in indices:
                    values[index] = vector

        if any(value is None for value in values):
            raise RuntimeError("text embedding cache did not resolve every input")
        return TextEmbeddingCacheResult(
            np.asarray(values, dtype=np.float32), tuple(keys), tuple(hits)
        )
