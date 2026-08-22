from __future__ import annotations

import re
from collections.abc import Sequence

from experience_control.core.models import CandidatePool, MemoryBundle
from experience_control.storage.sidecar_store import SidecarStore


UPSTREAM_COMMIT = "7441506db984b7c4da32e8dbeb2527f2e351270a"


class MRAgentMemoryBackend:
    """The only conversion boundary from MRAgent graph events to common bundles."""

    def __init__(self, memory_system, sidecar: SidecarStore | None = None):
        self.memory = memory_system
        self.sidecar = sidecar

    @staticmethod
    def _event_prefix(event_id: str) -> str:
        return re.sub(r"-\d+$", "", event_id)

    @staticmethod
    def _origin_ids(origin: str) -> tuple[str, ...]:
        return tuple(dict.fromkeys(re.findall(r"D\d+:\d+", origin or "")))

    def _group_ids(self, event_id: str) -> tuple[str, ...]:
        event = self.memory.episode_events[event_id]
        same_origin = tuple(
            candidate_id
            for candidate_id, candidate in self.memory.episode_events.items()
            if candidate.origin == event.origin
        )
        if same_origin:
            return same_origin
        prefix = self._event_prefix(event_id)
        return tuple(
            candidate_id
            for candidate_id in self.memory.episode_events
            if self._event_prefix(candidate_id) == prefix
        ) or (event_id,)

    def _raw_source(self, turn_id: str) -> str | None:
        session_id = turn_id.split(":", 1)[0]
        return self.memory.raw_text.get(session_id, {}).get(turn_id)

    def build_bundle(
        self, memory_id: str, retrieval_scores: dict[str, float] | None = None
    ) -> MemoryBundle:
        group_ids = self._group_ids(memory_id)
        events = [self.memory.episode_events[event_id] for event_id in group_ids]
        source_turn_ids = tuple(
            dict.fromkeys(
                turn_id
                for event in events
                for turn_id in self._origin_ids(event.origin)
            )
        )
        source_texts = tuple(
            text
            for text in (self._raw_source(turn_id) for turn_id in source_turn_ids)
            if text is not None
        )
        representative = events[0]
        bundle_id = f"M-{self._event_prefix(memory_id)}"
        snapshot = self.sidecar.get(bundle_id) if self.sidecar else None
        summary = " ".join(
            dict.fromkeys(event.text.strip() for event in events if event.text)
        )
        return MemoryBundle(
            memory_id=bundle_id,
            title=f"事件 {self._event_prefix(memory_id)}",
            summary=summary,
            timestamp=representative.time,
            source_session_ids=tuple(
                dict.fromkeys(turn_id.split(":", 1)[0] for turn_id in source_turn_ids)
            ),
            source_turn_ids=source_turn_ids,
            source_texts=source_texts,
            retrieval_scores=dict(retrieval_scores or {}),
            usage_notes=snapshot.usage_notes if snapshot else (),
            relations=snapshot.relations if snapshot else (),
            metadata={
                "backend": "mragent",
                "event_ids": group_ids,
                "sidecar_version": snapshot.version if snapshot else 0,
                "priority_delta": snapshot.priority_delta if snapshot else 0,
            },
        )

    def build_candidate_pool(
        self,
        task_id: str,
        ranked_memory_ids: Sequence[tuple[str, dict[str, float]]],
        candidate_k: int,
    ) -> CandidatePool:
        bundles = []
        seen_bundle_ids = set()
        for event_id, scores in ranked_memory_ids:
            bundle = self.build_bundle(event_id, scores)
            if bundle.memory_id in seen_bundle_ids:
                continue
            bundles.append(bundle)
            seen_bundle_ids.add(bundle.memory_id)
            if len(bundles) == candidate_k:
                break
        return CandidatePool(
            task_id=task_id,
            candidates=tuple(bundles),
            candidate_k=candidate_k,
            retrieval_policy="mragent-fixed-fusion-v1",
            source_commit=UPSTREAM_COMMIT,
        )
