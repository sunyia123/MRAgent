from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Sequence

from experience_control.core.models import MemoryBundle, OnlineTask
from experience_control.storage.sidecar_store import SidecarStore


BACKEND_VERSION = "raw-turn-backend-v1"


class RawTurnMemoryBackend:
    """Convert visible raw dialogue turns into deterministic common bundles."""

    def __init__(self, sidecar: SidecarStore | None = None):
        self.sidecar = sidecar

    @staticmethod
    def _memory_id(turn_id: str) -> str:
        normalized = re.sub(r"[^A-Za-z0-9]+", "-", turn_id).strip("-")
        if not normalized:
            raise ValueError("turn_id cannot produce an empty memory ID")
        return f"RT-{normalized}"

    def build(self, task: OnlineTask) -> tuple[MemoryBundle, ...]:
        bundles = []
        seen_ids = set()
        for session in task.sessions:
            session_index = int(session["session_index"])
            source_session_id = f"D{session_index}"
            official_session_id = str(session.get("session_id") or source_session_id)
            timestamp = session.get("date")
            for turn in session.get("turns", ()):
                turn_id = str(turn["turn_id"])
                memory_id = self._memory_id(turn_id)
                if memory_id in seen_ids:
                    raise ValueError(f"duplicate raw-turn memory ID: {memory_id}")
                seen_ids.add(memory_id)
                role = str(turn["role"])
                text = str(turn["content"])
                snapshot = self.sidecar.get(memory_id) if self.sidecar else None
                bundles.append(
                    MemoryBundle(
                        memory_id=memory_id,
                        title=f"原始轮次 {turn_id} ({role})",
                        summary=text,
                        timestamp=None if timestamp is None else str(timestamp),
                        source_session_ids=(source_session_id,),
                        source_turn_ids=(turn_id,),
                        source_texts=(text,),
                        usage_notes=snapshot.usage_notes if snapshot else (),
                        relations=snapshot.relations if snapshot else (),
                        metadata={
                            "backend": BACKEND_VERSION,
                            "role": role,
                            "official_session_id": official_session_id,
                            "sidecar_version": snapshot.version if snapshot else 0,
                            "priority_delta": snapshot.priority_delta if snapshot else 0,
                        },
                        experience_context={
                            "temporal_anchor": None
                            if timestamp is None
                            else str(timestamp),
                            "role": role,
                            "conversation_id": task.conversation_id,
                        },
                    )
                )
        return tuple(bundles)

    @staticmethod
    def history_hash(bundles: Sequence[MemoryBundle]) -> str:
        payload = [
            {
                "memory_id": bundle.memory_id,
                "timestamp": bundle.timestamp,
                "role": bundle.metadata.get("role"),
                "source_turn_ids": bundle.source_turn_ids,
                "source_texts": bundle.source_texts,
            }
            for bundle in bundles
        ]
        canonical = json.dumps(
            payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
