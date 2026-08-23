import json
from dataclasses import replace

from adapters.context.longmemeval import LongMemEvalContextAdapter
from experience_control.context import ContextBuilder, render_context
from experience_control.core.feature_flags import MethodFeatures
from experience_control.core.models import MemoryBundle, OnlineTask
from experience_control.core.usage_rules import (
    ConditionalUsageRule,
    RuleCondition,
    RuleParticipant,
    RuleText,
    ValidationEvidence,
)
from experience_control.rules import RuleConsolidator, RuleMatcher, UsageRuleStore


def _task() -> OnlineTask:
    return OnlineTask(
        task_id="q-1",
        conversation_id="q-1",
        question="When did Alice finish the project?",
        temporal_anchor="2026-08-23",
        sessions=(
            {
                "session_index": 1,
                "turns": (
                    {"turn_id": "D1:1", "role": "user", "content": "text"},
                ),
            },
        ),
    )


def _rule(*, status="validated", version=1) -> ConditionalUsageRule:
    return ConditionalUsageRule(
        rule_id="rule-1",
        participants=(
            RuleParticipant("M1", "member"),
            RuleParticipant("M2", "member"),
            RuleParticipant("M3", "member"),
        ),
        action="combine",
        conditions=(RuleCondition("task_intent", "eq", "temporal"),),
        task_scope=("longmemeval",),
        confidence=0.7,
        support_count=1,
        contradiction_count=0,
        status=status,
        valid_from=None,
        valid_until=None,
        provenance_task_ids=("source-1",),
        validation_ids=(),
        version=version,
    )


def test_context_is_deterministic_and_contains_no_evaluation_fields():
    context = ContextBuilder(LongMemEvalContextAdapter()).build(
        _task(), agent_features={"model": "fixed-reader"}
    )
    assert context.task_intent == "temporal"
    assert context.language == "en-US"
    assert context.context_hash() == context.context_hash()
    payload = json.dumps(context.canonical_dict(), sort_keys=True).casefold()
    assert all(token not in payload for token in ("gold", "evidence", "judge", "answer"))
    assert "Current task–environment context" in render_context(context)


def test_memory_bundle_legacy_payload_defaults_experience_context():
    value = MemoryBundle(
        "M1", "title", "summary", None, ("D1",), ("D1:1",), ("text",)
    ).to_dict()
    value.pop("experience_context")
    assert MemoryBundle.from_dict(value).experience_context == {}


def test_multimember_signature_is_order_normalized():
    rule = _rule()
    reordered = replace(rule, participants=tuple(reversed(rule.participants)))
    assert rule.signature() == reordered.signature()


def test_matcher_executes_conditions_locally_and_limits_tentative_rules():
    context = ContextBuilder(LongMemEvalContextAdapter()).build(_task())
    validated = _rule()
    tentative = replace(validated, rule_id="rule-2", status="tentative")
    mismatch = replace(
        validated,
        rule_id="rule-3",
        conditions=(RuleCondition("task_intent", "eq", "preference"),),
    )
    matches = RuleMatcher().match(context, (tentative, mismatch, validated))
    assert [match.rule.rule_id for match in matches] == ["rule-1", "rule-2"]
    strict = RuleMatcher().match(
        context,
        (tentative, validated),
        features=MethodFeatures(require_validated_rules=True),
    )
    assert [match.rule.rule_id for match in strict] == ["rule-1"]


def test_store_versions_rules_and_mirrors_validation(tmp_path):
    store = UsageRuleStore(tmp_path / "rules")
    store.append_rule(_rule(), texts=(RuleText("rule-1", "en-US", "combine"),))
    evidence = ValidationEvidence(
        validation_id="v-1",
        validation_type="combination",
        task_id="q-1",
        participant_memory_ids=("M1", "M2", "M3"),
        context_hash="context",
        verdict="supported",
        metric_changes={"judge_accuracy": 1.0},
        reader_cache_keys=("reader",),
        judge_cache_keys=("judge",),
    )
    result = RuleConsolidator(store).consolidate(
        (_rule(),), task_id="q-2", evidence=(evidence,)
    )
    assert result.written_rules[0].version == 2
    assert result.written_rules[0].support_count == 2
    assert result.written_rules[0].status == "validated"
    assert store.get("rule-1").validation_ids == ("v-1",)
    events = [json.loads(line)["event"] for line in store.mirror_path.read_text(encoding="utf-8").splitlines()]
    assert events == [
        "rule_version_appended",
        "rule_version_appended",
        "validation_evidence_appended",
    ]


def test_inconclusive_validation_is_recorded_without_changing_rule_counts(tmp_path):
    store = UsageRuleStore(tmp_path / "rules")
    tentative = _rule(status="tentative")
    store.append_rule(tentative)
    evidence = ValidationEvidence(
        validation_id="v-inconclusive",
        validation_type="combination",
        task_id="q-2",
        participant_memory_ids=("M1", "M2", "M3"),
        context_hash="context",
        verdict="inconclusive",
        metric_changes={"f1_delta": 0.2},
        reader_cache_keys=("reader",),
        judge_cache_keys=("judge",),
        rationale="Judge and F1 did not provide a decisive result.",
    )

    result = RuleConsolidator(store).consolidate(
        (tentative,), task_id="q-2", evidence=(evidence,)
    )

    revised = result.written_rules[0]
    assert revised.status == "tentative"
    assert revised.support_count == 1
    assert revised.contradiction_count == 0
    assert revised.validation_ids == ("v-inconclusive",)


def test_store_enforces_active_rule_limit(tmp_path):
    store = UsageRuleStore(tmp_path / "rules")
    store.append_rule(_rule())
    second = replace(_rule(), rule_id="rule-2", action="avoid")
    result = RuleConsolidator(store, max_active_rules_per_memory=1).consolidate(
        (second,), task_id="q-2"
    )
    assert result.written_rules == ()
    assert result.skipped_rule_ids == ("rule-2",)
