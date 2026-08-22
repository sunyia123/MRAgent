from __future__ import annotations

from typing import Protocol, Sequence

from experience_control.core.models import CandidatePool, MemoryBundle, ReaderResult, TaskBrief


class MemoryBackend(Protocol):
    def build_bundle(
        self, memory_id: str, retrieval_scores: dict[str, float] | None = None
    ) -> MemoryBundle:
        ...

    def build_candidate_pool(
        self,
        task_id: str,
        ranked_memory_ids: Sequence[tuple[str, dict[str, float]]],
        candidate_k: int,
    ) -> CandidatePool:
        ...


class MarkdownChatModel(Protocol):
    def chat_markdown(self, messages: list[dict[str, str]], *, temperature: float) -> str:
        ...


class FixedReaderProtocol(Protocol):
    def answer(
        self, task: TaskBrief, bundles: Sequence[MemoryBundle]
    ) -> ReaderResult:
        ...
