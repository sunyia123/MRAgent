from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Sequence

from experience_control.core.context import ContextState
from experience_control.core.models import MemoryBundle, ReaderResult, TaskBrief
from experience_control.reader.fixed import FixedReader
from experience_control.prompts.concepts import CONCEPT_CONTRACT_VERSION
from experience_control.prompts.contracts import PROMPT_CONTRACT_VERSION
from experience_control.rendering.memory_card import render_memory_card


READER_PROMPT_VERSION = "fixed-reader-v1"


@dataclass(frozen=True)
class CachedReaderResult:
    result: ReaderResult
    cache_key: str
    cached: bool


class ContentCachedReader:
    def __init__(
        self,
        model,
        cache_path: str | Path,
        *,
        model_id: str,
        temperature: float = 0.1,
        max_retries: int = 2,
        prompt_version: str = READER_PROMPT_VERSION,
        locale: str = "zh-CN",
        include_usage_metadata: bool = True,
    ):
        self.model = model
        self.cache_path = Path(cache_path)
        self.model_id = model_id
        self.temperature = temperature
        self.max_retries = max_retries
        self.prompt_version = prompt_version
        if locale not in {"zh-CN", "en-US"}:
            raise ValueError("Reader locale must be zh-CN or en-US")
        self.locale = locale
        self.include_usage_metadata = include_usage_metadata

    def _key(
        self,
        task: TaskBrief,
        bundles: Sequence[MemoryBundle],
        context: ContextState | None = None,
    ) -> tuple[str, tuple[MemoryBundle, ...], dict]:
        ordered = tuple(sorted(bundles, key=lambda bundle: bundle.memory_id))
        locale = self.locale if context is None else context.language
        rendered = "\n\n".join(
            render_memory_card(
                bundle,
                locale=locale,
                include_usage_metadata=self.include_usage_metadata,
            )
            for bundle in ordered
        )
        memory_text_hash = hashlib.sha256(rendered.encode("utf-8")).hexdigest()
        payload = {
            "question": task.raw_question,
            "selected_memory_ids": [bundle.memory_id for bundle in ordered],
            "memory_text_hash": memory_text_hash,
            "reader_model": self.model_id,
            "reader_prompt_version": self.prompt_version,
            "temperature": self.temperature,
            "language": locale,
            "context_constraints_hash": (
                None if context is None else context.context_hash()
            ),
            "prompt_contract_version": (
                None if context is None else PROMPT_CONTRACT_VERSION
            ),
            "concept_contract_version": (
                None if context is None else CONCEPT_CONTRACT_VERSION
            ),
        }
        canonical = json.dumps(
            payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest(), ordered, payload

    def _cached(self, key: str) -> ReaderResult | None:
        if not self.cache_path.exists():
            return None
        with self.cache_path.open(encoding="utf-8") as stream:
            for line in stream:
                if not line.strip():
                    continue
                record = json.loads(line)
                if record["cache_key"] == key:
                    value = record["result"]
                    return ReaderResult(
                        answer=value["answer"],
                        cited_memory_ids=tuple(value["cited_memory_ids"]),
                        rationale=value["rationale"],
                        raw_response=value["raw_response"],
                    )
        return None

    def answer(
        self,
        task: TaskBrief,
        bundles: Sequence[MemoryBundle],
        *,
        context: ContextState | None = None,
    ) -> CachedReaderResult:
        key, ordered, payload = self._key(task, bundles, context)
        cached = self._cached(key)
        if cached is not None:
            return CachedReaderResult(cached, key, True)
        result = FixedReader(
            self.model,
            temperature=self.temperature,
            max_retries=self.max_retries,
            locale=self.locale,
            include_usage_metadata=self.include_usage_metadata,
        ).answer(task, ordered, context=context)
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        with self.cache_path.open("a", encoding="utf-8", newline="\n") as output:
            output.write(
                json.dumps(
                    {"cache_key": key, "input": payload, "result": asdict(result)},
                    ensure_ascii=False,
                    sort_keys=True,
                )
                + "\n"
            )
            output.flush()
        return CachedReaderResult(result, key, False)
