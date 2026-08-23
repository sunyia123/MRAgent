from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Sequence

from experience_control.core.usage_rules import (
    ConditionalUsageRule,
    RuleCondition,
    RuleParticipant,
    RuleText,
    ValidationEvidence,
)
from experience_control.storage.sidecar_store import SidecarStore


@dataclass(frozen=True)
class MemoryUsageNote:
    memory_id: str
    version: int
    locale: str
    note: str
    priority_delta: int
    provenance: dict[str, str]


class UsageRuleStore:
    """Versioned conditional rules with an append-only JSONL mirror."""

    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.database_path = self.root / "usage_rules.sqlite"
        self.mirror_path = self.root / "usage_rules.jsonl"
        self._initialize()

    def _initialize(self) -> None:
        with sqlite3.connect(self.database_path) as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS usage_rules (
                    rule_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    task_scope_json TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    support_count INTEGER NOT NULL,
                    observation_count INTEGER NOT NULL DEFAULT 0,
                    validation_support_count INTEGER NOT NULL DEFAULT 0,
                    contradiction_count INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    valid_from TEXT,
                    valid_until TEXT,
                    provenance_task_ids_json TEXT NOT NULL,
                    validation_ids_json TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    signature TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY(rule_id, version)
                );
                CREATE TABLE IF NOT EXISTS rule_participants (
                    rule_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    position INTEGER NOT NULL,
                    memory_id TEXT NOT NULL,
                    participant_role TEXT NOT NULL,
                    PRIMARY KEY(rule_id, version, position)
                );
                CREATE TABLE IF NOT EXISTS rule_conditions (
                    rule_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    position INTEGER NOT NULL,
                    field TEXT NOT NULL,
                    operator TEXT NOT NULL,
                    value_json TEXT NOT NULL,
                    PRIMARY KEY(rule_id, version, position)
                );
                CREATE TABLE IF NOT EXISTS rule_evidence (
                    validation_id TEXT PRIMARY KEY,
                    rule_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    task_id TEXT NOT NULL,
                    evidence_type TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    context_hash TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS rule_texts (
                    rule_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    locale TEXT NOT NULL,
                    note TEXT NOT NULL,
                    PRIMARY KEY(rule_id, version, locale)
                );
                CREATE TABLE IF NOT EXISTS memory_usage_notes (
                    memory_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    locale TEXT NOT NULL,
                    note TEXT NOT NULL,
                    priority_delta INTEGER NOT NULL,
                    provenance_json TEXT NOT NULL,
                    PRIMARY KEY(memory_id, version, locale)
                );
                """
            )
            columns = {
                str(row[1])
                for row in connection.execute("PRAGMA table_info(usage_rules)")
            }
            if "observation_count" not in columns:
                connection.execute(
                    "ALTER TABLE usage_rules ADD COLUMN observation_count INTEGER NOT NULL DEFAULT 0"
                )
            if "validation_support_count" not in columns:
                connection.execute(
                    "ALTER TABLE usage_rules ADD COLUMN validation_support_count INTEGER NOT NULL DEFAULT 0"
                )
            connection.execute(
                """
                UPDATE usage_rules
                SET observation_count = 1
                WHERE observation_count = 0
                """
            )
            connection.execute(
                """
                UPDATE usage_rules
                SET validation_support_count = support_count
                WHERE validation_support_count = 0 AND support_count > 0
                """
            )

    def _mirror(self, event: str, payload: dict[str, object]) -> None:
        value = {
            "event": event,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            **payload,
        }
        with self.mirror_path.open("a", encoding="utf-8", newline="\n") as output:
            output.write(json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n")
            output.flush()

    def append_rule(
        self,
        rule: ConditionalUsageRule,
        *,
        texts: Iterable[RuleText] = (),
    ) -> ConditionalUsageRule:
        text_values = tuple(texts)
        if any(text.rule_id != rule.rule_id for text in text_values):
            raise ValueError("rule text belongs to a different rule")
        with sqlite3.connect(self.database_path) as connection:
            exists = connection.execute(
                "SELECT 1 FROM usage_rules WHERE rule_id = ? AND version = ?",
                (rule.rule_id, rule.version),
            ).fetchone()
            if exists:
                raise FileExistsError(
                    f"rule version already exists: {rule.rule_id}@{rule.version}"
                )
            connection.execute(
                """
                INSERT INTO usage_rules (
                    rule_id, action, task_scope_json, confidence, support_count,
                    observation_count, validation_support_count,
                    contradiction_count, status, valid_from, valid_until,
                    provenance_task_ids_json, validation_ids_json, version,
                    signature, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rule.rule_id,
                    rule.action,
                    json.dumps(rule.task_scope, ensure_ascii=False),
                    rule.confidence,
                    rule.support_count,
                    rule.observation_count,
                    rule.validation_support_count,
                    rule.contradiction_count,
                    rule.status,
                    rule.valid_from,
                    rule.valid_until,
                    json.dumps(rule.provenance_task_ids, ensure_ascii=False),
                    json.dumps(rule.validation_ids, ensure_ascii=False),
                    rule.version,
                    rule.signature(),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            connection.executemany(
                "INSERT INTO rule_participants VALUES (?, ?, ?, ?, ?)",
                [
                    (
                        rule.rule_id,
                        rule.version,
                        index,
                        participant.memory_id,
                        participant.role,
                    )
                    for index, participant in enumerate(rule.participants)
                ],
            )
            connection.executemany(
                "INSERT INTO rule_conditions VALUES (?, ?, ?, ?, ?, ?)",
                [
                    (
                        rule.rule_id,
                        rule.version,
                        index,
                        condition.field,
                        condition.operator,
                        json.dumps(condition.value, ensure_ascii=False),
                    )
                    for index, condition in enumerate(rule.conditions)
                ],
            )
            connection.executemany(
                "INSERT INTO rule_texts VALUES (?, ?, ?, ?)",
                [
                    (rule.rule_id, rule.version, text.locale, text.note)
                    for text in text_values
                ],
            )
        self._mirror(
            "rule_version_appended",
            {
                "rule": rule.canonical_dict(),
                "texts": [text.__dict__ for text in text_values],
            },
        )
        return rule

    def _load(self, rule_id: str, version: int) -> ConditionalUsageRule:
        with sqlite3.connect(self.database_path) as connection:
            row = connection.execute(
                """
                SELECT action, task_scope_json, confidence, support_count,
                       observation_count, validation_support_count,
                       contradiction_count, status, valid_from, valid_until,
                       provenance_task_ids_json, validation_ids_json
                FROM usage_rules WHERE rule_id = ? AND version = ?
                """,
                (rule_id, version),
            ).fetchone()
            if row is None:
                raise KeyError(f"unknown rule version: {rule_id}@{version}")
            participants = tuple(
                RuleParticipant(memory_id=value[0], role=value[1])
                for value in connection.execute(
                    """
                    SELECT memory_id, participant_role FROM rule_participants
                    WHERE rule_id = ? AND version = ? ORDER BY position
                    """,
                    (rule_id, version),
                ).fetchall()
            )
            conditions = tuple(
                RuleCondition.from_dict(
                    {"field": value[0], "operator": value[1], "value": json.loads(value[2])}
                )
                for value in connection.execute(
                    """
                    SELECT field, operator, value_json FROM rule_conditions
                    WHERE rule_id = ? AND version = ? ORDER BY position
                    """,
                    (rule_id, version),
                ).fetchall()
            )
        return ConditionalUsageRule(
            rule_id=rule_id,
            participants=participants,
            action=row[0],
            conditions=conditions,
            task_scope=tuple(json.loads(row[1])),
            confidence=float(row[2]),
            support_count=int(row[5]),
            observation_count=int(row[4]),
            validation_support_count=int(row[5]),
            contradiction_count=int(row[6]),
            status=row[7],
            valid_from=row[8],
            valid_until=row[9],
            provenance_task_ids=tuple(json.loads(row[10])),
            validation_ids=tuple(json.loads(row[11])),
            version=version,
        )

    def get(self, rule_id: str, version: int | None = None) -> ConditionalUsageRule:
        if version is None:
            with sqlite3.connect(self.database_path) as connection:
                row = connection.execute(
                    "SELECT MAX(version) FROM usage_rules WHERE rule_id = ?",
                    (rule_id,),
                ).fetchone()
            if row is None or row[0] is None:
                raise KeyError(f"unknown rule: {rule_id}")
            version = int(row[0])
        return self._load(rule_id, version)

    def latest_rules(self, *, include_retired: bool = False) -> tuple[ConditionalUsageRule, ...]:
        with sqlite3.connect(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT rule_id, MAX(version) FROM usage_rules
                GROUP BY rule_id ORDER BY rule_id
                """
            ).fetchall()
        values = tuple(self._load(str(rule_id), int(version)) for rule_id, version in rows)
        if include_retired:
            return values
        return tuple(rule for rule in values if rule.status != "retired")

    def texts(self, rule_id: str, version: int | None = None) -> tuple[RuleText, ...]:
        rule = self.get(rule_id, version)
        with sqlite3.connect(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT locale, note FROM rule_texts
                WHERE rule_id = ? AND version = ? ORDER BY locale
                """,
                (rule.rule_id, rule.version),
            ).fetchall()
        return tuple(RuleText(rule.rule_id, locale, note) for locale, note in rows)

    def append_evidence(
        self,
        rule: ConditionalUsageRule,
        evidence: ValidationEvidence,
    ) -> None:
        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                "INSERT INTO rule_evidence VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    evidence.validation_id,
                    rule.rule_id,
                    rule.version,
                    evidence.task_id,
                    evidence.validation_type,
                    evidence.verdict,
                    evidence.context_hash,
                    json.dumps(evidence.canonical_dict(), ensure_ascii=False, sort_keys=True),
                ),
            )
        self._mirror(
            "validation_evidence_appended",
            {"rule_id": rule.rule_id, "version": rule.version, "evidence": evidence.canonical_dict()},
        )

    def active_count(self, memory_id: str) -> int:
        return sum(
            rule.status != "retired"
            and any(participant.memory_id == memory_id for participant in rule.participants)
            for rule in self.latest_rules(include_retired=True)
        )

    def append_memory_note(
        self,
        memory_id: str,
        *,
        locale: str,
        note: str,
        priority_delta: int,
        provenance: dict[str, str],
    ) -> MemoryUsageNote:
        if priority_delta not in {-1, 0, 1}:
            raise ValueError("priority_delta must be -1, 0, or 1")
        with sqlite3.connect(self.database_path) as connection:
            row = connection.execute(
                "SELECT COALESCE(MAX(version), 0) FROM memory_usage_notes WHERE memory_id = ?",
                (memory_id,),
            ).fetchone()
            version = int(row[0]) + 1
            connection.execute(
                "INSERT INTO memory_usage_notes VALUES (?, ?, ?, ?, ?, ?)",
                (
                    memory_id,
                    version,
                    locale,
                    note,
                    priority_delta,
                    json.dumps(provenance, ensure_ascii=False, sort_keys=True),
                ),
            )
        value = MemoryUsageNote(memory_id, version, locale, note, priority_delta, provenance)
        self._mirror("memory_usage_note_appended", value.__dict__)
        return value

    def import_sidecar_notes(
        self,
        sidecar: SidecarStore,
        memory_ids: Sequence[str],
        *,
        locale: str,
    ) -> tuple[MemoryUsageNote, ...]:
        imported = []
        for memory_id in memory_ids:
            snapshot = sidecar.get(memory_id)
            if not snapshot.usage_notes:
                continue
            imported.append(
                self.append_memory_note(
                    memory_id,
                    locale=locale,
                    note="\n".join(snapshot.usage_notes),
                    priority_delta=snapshot.priority_delta,
                    provenance={"source": "legacy_sidecar", "version": str(snapshot.version)},
                )
            )
        return tuple(imported)


__all__ = ["MemoryUsageNote", "UsageRuleStore"]
