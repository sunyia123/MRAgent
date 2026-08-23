import json
import sqlite3
from dataclasses import replace

from experience_control.core.models import CandidatePool, MemoryBundle
from experience_control.core.usage_rules import (
    ConditionalUsageRule,
    RelationClaim,
    RuleParticipant,
    ValidationEvidence,
)
from experience_control.feedback import RuleValidationOrchestrator
from experience_control.rules import RuleConsolidator, UsageRuleStore


def _bundle(memory_id: str) -> MemoryBundle:
    return MemoryBundle(memory_id, memory_id, memory_id, None, ("D1",), (memory_id,), (memory_id,))


def _pool() -> CandidatePool:
    return CandidatePool("q", tuple(_bundle(f"M{i}") for i in range(1, 6)), 5, "test", "commit")


def _rule(
    action: str = "combine",
    participants: tuple[RuleParticipant, ...] = (
        RuleParticipant("M1"),
        RuleParticipant("M2"),
    ),
) -> ConditionalUsageRule:
    return ConditionalUsageRule(
        rule_id=f"rule-{action}",
        participants=participants,
        action=action,
        conditions=(),
        task_scope=("test",),
        confidence=0.6,
        support_count=0,
        contradiction_count=0,
        status="tentative",
        valid_from=None,
        valid_until=None,
        provenance_task_ids=("q",),
        validation_ids=(),
        version=1,
        observation_count=1,
        validation_support_count=0,
    )


def _evidence(verdict: str, validation_id: str) -> ValidationEvidence:
    return ValidationEvidence(
        validation_id=validation_id,
        validation_type="combination",
        task_id="q",
        participant_memory_ids=("M1", "M2"),
        context_hash="context",
        verdict=verdict,
        metric_changes={},
        reader_cache_keys=(),
        judge_cache_keys=(),
    )


def test_rule_counts_separate_observation_and_validation(tmp_path):
    store = UsageRuleStore(tmp_path / "rules")
    proposal = _rule()
    first = RuleConsolidator(store).consolidate((proposal,), task_id="q").written_rules[0]
    assert (first.observation_count, first.validation_support_count) == (1, 0)
    second = RuleConsolidator(store).consolidate(
        (proposal,), task_id="q2", evidence=(_evidence("supported", "v1"),)
    ).written_rules[0]
    assert second.status == "validated"
    assert (second.observation_count, second.validation_support_count) == (2, 1)
    assert second.support_count == second.validation_support_count


def test_inconclusive_keeps_counts_and_two_contradictions_retire(tmp_path):
    store = UsageRuleStore(tmp_path / "rules")
    proposal = _rule()
    consolidator = RuleConsolidator(store)
    first = consolidator.consolidate(
        (proposal,), task_id="q", evidence=(_evidence("inconclusive", "vi"),)
    ).written_rules[0]
    assert (first.status, first.validation_support_count, first.contradiction_count) == (
        "tentative", 0, 0
    )
    second = consolidator.consolidate(
        (proposal,), task_id="q2", evidence=(_evidence("contradicted", "vc1"),)
    ).written_rules[0]
    assert second.status == "tentative"
    third = consolidator.consolidate(
        (proposal,), task_id="q3", evidence=(_evidence("contradicted", "vc2"),)
    ).written_rules[0]
    assert third.status == "retired"


def test_store_migrates_legacy_counts(tmp_path):
    root = tmp_path / "rules"
    store = UsageRuleStore(root)
    store.append_rule(replace(_rule(), support_count=2, validation_support_count=2))
    with sqlite3.connect(store.database_path) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(usage_rules)")}
    assert {"observation_count", "validation_support_count"}.issubset(columns)
    loaded = store.get("rule-combine")
    assert loaded.validation_support_count == 2
    mirror = json.loads(store.mirror_path.read_text(encoding="utf-8").splitlines()[0])
    assert mirror["rule"]["observation_count"] == 1


def test_store_opens_pre_split_sqlite_without_rewriting_legacy_support(tmp_path):
    root = tmp_path / "legacy"
    root.mkdir()
    database = root / "usage_rules.sqlite"
    with sqlite3.connect(database) as connection:
        connection.execute(
            """
            CREATE TABLE usage_rules (
                rule_id TEXT NOT NULL, action TEXT NOT NULL,
                task_scope_json TEXT NOT NULL, confidence REAL NOT NULL,
                support_count INTEGER NOT NULL,
                contradiction_count INTEGER NOT NULL, status TEXT NOT NULL,
                valid_from TEXT, valid_until TEXT,
                provenance_task_ids_json TEXT NOT NULL,
                validation_ids_json TEXT NOT NULL, version INTEGER NOT NULL,
                signature TEXT NOT NULL, created_at TEXT NOT NULL,
                PRIMARY KEY(rule_id, version)
            )
            """
        )
        connection.execute(
            "INSERT INTO usage_rules VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "legacy", "avoid", "[]", 0.5, 3, 1, "validated",
                None, None, '["q"]', "[]", 1, "signature", "now",
            ),
        )
    UsageRuleStore(root)
    with sqlite3.connect(database) as connection:
        row = connection.execute(
            "SELECT support_count, observation_count, validation_support_count "
            "FROM usage_rules WHERE rule_id = 'legacy'"
        ).fetchone()
    assert row == (3, 1, 3)


def test_orchestrator_prefers_aligned_combine_and_caps_unique_sets():
    combine = replace(
        _rule(
            participants=(RuleParticipant("M1"), RuleParticipant("M2"), RuleParticipant("M3"))
        ),
        rule_id="combine",
    )
    avoid = _rule("avoid", (RuleParticipant("M2", "target"),))
    claim = RelationClaim(
        ("M3", "M2", "M1"), "complementary", (), 0.8, "joint coverage"
    )
    plan = RuleValidationOrchestrator(max_intervention_sets=2).plan(
        task_id="q",
        pool=_pool(),
        selected_memory_ids=("M1", "M2", "M3", "M4"),
        proposed_rules=(avoid, combine),
        selection_relation_claims=(claim,),
    )
    assert plan is not None
    assert plan.rule.rule_id == "combine"
    assert plan.priority == 1
    assert len(plan.intervention.variants) == 2
    assert all("M4" in value.active_memory_ids for value in plan.intervention.variants)


def test_orchestrator_leaves_unselected_rules_tentative():
    unaligned = _rule()
    avoid = _rule("avoid", (RuleParticipant("M3", "target"),))
    plan = RuleValidationOrchestrator().plan(
        task_id="q",
        pool=_pool(),
        selected_memory_ids=("M1", "M2", "M3"),
        proposed_rules=(unaligned, avoid),
    )
    assert plan is not None and plan.rule.rule_id == "rule-avoid"
    assert unaligned.status == "tentative"
    assert plan.intervention.variants[0].active_memory_ids == ("M1", "M2")
