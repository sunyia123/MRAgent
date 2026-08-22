from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Sequence


class CachedMarkdownModel:
    """Replay raw Markdown calls by actual prompt content, never by method ID."""

    def __init__(
        self,
        model,
        cache_path: str | Path,
        *,
        model_id: str,
        prompt_version: str,
    ):
        self.model = model
        self.cache_path = Path(cache_path)
        self.model_id = model_id
        self.prompt_version = prompt_version
        self.keys_used: list[str] = []
        self.cache_hits: list[bool] = []

    def _key(self, messages: Sequence[dict[str, str]], temperature: float) -> str:
        payload = {
            "messages": list(messages),
            "model": self.model_id,
            "prompt_version": self.prompt_version,
            "temperature": temperature,
        }
        canonical = json.dumps(
            payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _cached(self, key: str) -> str | None:
        if not self.cache_path.exists():
            return None
        with self.cache_path.open(encoding="utf-8") as stream:
            for line in stream:
                if not line.strip():
                    continue
                record = json.loads(line)
                if record["cache_key"] == key:
                    return str(record["content"])
        return None

    def chat_markdown(
        self, messages: list[dict[str, str]], *, temperature: float
    ) -> str:
        key = self._key(messages, temperature)
        self.keys_used.append(key)
        cached = self._cached(key)
        if cached is not None:
            self.cache_hits.append(True)
            return cached
        content = self.model.chat_markdown(messages, temperature=temperature)
        if not isinstance(content, str):
            raise TypeError("cached Markdown model requires string content")
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "cache_key": key,
            "model": self.model_id,
            "prompt_version": self.prompt_version,
            "temperature": temperature,
            "messages": messages,
            "content": content,
        }
        with self.cache_path.open("a", encoding="utf-8", newline="\n") as output:
            output.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
            output.flush()
        self.cache_hits.append(False)
        return content
