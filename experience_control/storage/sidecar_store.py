from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from experience_control.core.models import MemoryRelation


@dataclass(frozen=True)
class SidecarSnapshot:
    memory_id: str
    version: int
    usage_notes: tuple[str, ...]
    priority_delta: int
    relations: tuple[MemoryRelation, ...]
    provenance: dict[str, str]


class SidecarStore:
    """Versioned usage metadata kept strictly outside the factual memory graph."""

    _RELATION_TYPES = {"combine_with", "prefer_over", "avoid_for"}

    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.versions_path = self.root / "memory_versions.jsonl"
        self.relations_path = self.root / "relations.sqlite"
        with sqlite3.connect(self.relations_path) as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS relations (
                    source_memory_id TEXT NOT NULL,
                    target_memory_id TEXT NOT NULL,
                    relation_type TEXT NOT NULL,
                    note TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    PRIMARY KEY (
                        source_memory_id, target_memory_id, relation_type, version
                    )
                )
                """
            )

    def _latest_record(self, memory_id: str) -> dict | None:
        if not self.versions_path.exists():
            return None
        latest = None
        with self.versions_path.open(encoding="utf-8") as stream:
            for line in stream:
                record = json.loads(line)
                if record["memory_id"] == memory_id:
                    latest = record
        return latest

    def get(self, memory_id: str) -> SidecarSnapshot:
        record = self._latest_record(memory_id) or {
            "memory_id": memory_id,
            "version": 0,
            "usage_notes": [],
            "priority_delta": 0,
            "provenance": {},
        }
        with sqlite3.connect(self.relations_path) as connection:
            rows = connection.execute(
                """
                SELECT relation_type, target_memory_id, note
                FROM relations
                WHERE source_memory_id = ? AND version = ?
                ORDER BY relation_type, target_memory_id
                """,
                (memory_id, record["version"]),
            ).fetchall()
        relations = tuple(MemoryRelation(*row) for row in rows)
        return SidecarSnapshot(
            memory_id=memory_id,
            version=int(record["version"]),
            usage_notes=tuple(record.get("usage_notes", ())),
            priority_delta=int(record.get("priority_delta", 0)),
            relations=relations,
            provenance=dict(record.get("provenance", {})),
        )

    def append(
        self,
        memory_id: str,
        *,
        usage_notes: Iterable[str],
        priority_delta: int,
        relations: Iterable[MemoryRelation] = (),
        provenance: dict[str, str] | None = None,
    ) -> SidecarSnapshot:
        if priority_delta not in {-1, 0, 1}:
            raise ValueError("priority_delta must be -1, 0, or 1")
        relation_list = tuple(relations)
        invalid = {
            relation.relation_type
            for relation in relation_list
            if relation.relation_type not in self._RELATION_TYPES
        }
        if invalid:
            raise ValueError(f"unsupported relation types: {sorted(invalid)}")

        version = self.get(memory_id).version + 1
        record = {
            "memory_id": memory_id,
            "version": version,
            "usage_notes": list(usage_notes),
            "priority_delta": priority_delta,
            "provenance": dict(provenance or {}),
        }
        with self.versions_path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
            stream.flush()

        with sqlite3.connect(self.relations_path) as connection:
            connection.executemany(
                """
                INSERT INTO relations (
                    source_memory_id, target_memory_id, relation_type, note, version
                ) VALUES (?, ?, ?, ?, ?)
                """,
                [
                    (
                        memory_id,
                        relation.target_memory_id,
                        relation.relation_type,
                        relation.note,
                        version,
                    )
                    for relation in relation_list
                ],
            )
        return self.get(memory_id)
