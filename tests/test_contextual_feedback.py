from dataclasses import replace

import pytest

from experience_control.audit import RelationInterventionValidator
from experience_control.core.context import ContextState
from experience_control.core.models import (
    CandidatePool,
    MemoryBundle,
    OnlineTask,
    ReaderResult,
)
from experience_control.core.usage_rules import ValidationEvidence
from experience_control.feedback.review_parser_en import parse_review_en
from experience_control.feedback.review_parser_zh import parse_review_zh
from experience_control.feedback.leakage_sanitizer import LeakageSanitizer
from experience_control.feedback.rule_update_policy import RuleUpdatePolicy
from experience_control.feedback.set_contribution_reviewer import (
    SetContributionReviewer,
)
from experience_control.feedback.set_rule_proposer import SetRuleProposer
from experience_control.rules import RuleConsolidator, UsageRuleStore


class SequenceModel:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def chat_markdown(self, messages, *, temperature):
        self.calls.append((messages, temperature))
        return self.responses.pop(0)


def _context(locale="en-US"):
    return ContextState(
        "q1",
        "longmemeval",
        locale,
        "2026-08-23",
        "temporal",
        ("Alice",),
        {},
        {},
        {},
        "test-v1",
    )


def _task():
    return OnlineTask("q1", "c1", "When did Alice finish?", "2026-08-23", ())


def _bundle(memory_id):
    return MemoryBundle(
        memory_id,
        memory_id,
        f"fact {memory_id}",
        "2026-01-01",
        ("D1",),
        (f"D1:{memory_id}",),
        (f"fact {memory_id}",),
    )


EN_REVIEW = """## Member M1
Label: helpful
Confidence: high
Evidence sufficient: yes
Rationale: supplies the completion time
Applicable context: task_intent eq temporal
Inapplicable context: task_intent eq future_plan
Usage guidance: use for completed-event timing

## Member M2
Label: no clear effect
Confidence: medium
Evidence sufficient: yes
Rationale: repeats background detail
Applicable context: task_intent eq temporal
Inapplicable context: None
Usage guidance: omit when M1 already supplies the time

## Relation M1, M2
Type: redundant
Assessment: likely supported
Confidence: medium
Rationale: M2 adds no needed fact
Applicable context: task_intent eq temporal
Requested validation: deletion

## Proposed rule draft-1
Participants: M1:member, M2:member
Action: prefer
Conditions: task_intent eq temporal
Task scope: temporal
Confidence: 0.75
Status: tentative
"""


ZH_REVIEW = """## 成员 M1
判断：有帮助
置信度：高
证据充分：是
依据：提供完成时间
适用环境：task_intent eq temporal
不适用环境：task_intent eq future_plan
使用说明：用于已完成事件的时间问题

## 成员 M2
判断：无明显作用
置信度：中
证据充分：是
依据：重复背景细节
适用环境：task_intent eq temporal
不适用环境：无
使用说明：M1 已提供时间时省略

## 关系 M1, M2
类型：冗余
评估：可能得到支持
置信度：中
依据：M2 未增加必要事实
适用环境：task_intent eq temporal
请求验证：删除

## 提议规则 draft-1
参与经验：M1:member, M2:member
动作：优先使用
条件：task_intent eq temporal
任务范围：temporal
置信度：0.75
状态：临时
"""


def test_bilingual_set_review_parsers_share_the_internal_contract():
    kwargs = {"expected_memory_ids": ("M1", "M2"), "task_id": "q1"}
    english = parse_review_en(EN_REVIEW, **kwargs)
    chinese = parse_review_zh(ZH_REVIEW, **kwargs)
    assert [item.label for item in english.member_attributions] == [
        item.label for item in chinese.member_attributions
    ] == ["helpful", "no_clear_effect"]
    assert english.relation_attributions[0].relation_type == chinese.relation_attributions[0].relation_type == "redundant"
    assert english.proposed_rules[0].signature_payload() == chinese.proposed_rules[0].signature_payload()


def test_reviewer_resolves_positional_memory_aliases_to_frozen_ids():
    review = parse_review_en(
        EN_REVIEW.replace("M1", "M-1").replace("M2", "M-2"),
        expected_memory_ids=("RT-D30-3", "RT-D30-5"),
        task_id="q1",
    )

    assert tuple(item.memory_id for item in review.member_attributions) == (
        "RT-D30-3",
        "RT-D30-5",
    )
    assert review.relation_attributions[0].participant_memory_ids == (
        "RT-D30-3",
        "RT-D30-5",
    )
    assert tuple(
        item.memory_id for item in review.proposed_rules[0].participants
    ) == ("RT-D30-3", "RT-D30-5")

    prefixed = parse_review_en(
        EN_REVIEW.replace("M1", "M-D30-3").replace("M2", "M-D30-5"),
        expected_memory_ids=("RT-D30-3", "RT-D30-5"),
        task_id="q1",
    )
    assert tuple(item.memory_id for item in prefixed.member_attributions) == (
        "RT-D30-3",
        "RT-D30-5",
    )


def test_leakage_sanitizer_treats_short_numeric_answers_as_whole_tokens():
    sanitizer = LeakageSanitizer()
    sanitizer.validate(
        ("Use for events completed by 2023/05/24.",),
        forbidden_texts=("4",),
    )
    with pytest.raises(ValueError, match="forbidden"):
        sanitizer.validate(
            ("The count is 4.",),
            forbidden_texts=("4",),
        )


def test_reviewer_preserves_natural_language_conditions_as_semantic_matches():
    review = parse_review_en(
        EN_REVIEW.replace(
            "Conditions: task_intent eq temporal",
            "Conditions: task_intent equals recall of a specific play title; None",
        ),
        expected_memory_ids=("M1", "M2"),
        task_id="q1",
    )

    condition = review.proposed_rules[0].conditions[0]
    assert condition.field == "task_context"
    assert condition.operator == "semantic_match"
    assert condition.value == "task_intent equals recall of a specific play title"

    between = parse_review_en(
        EN_REVIEW.replace(
            "Applicable context: task_intent eq temporal",
            "Applicable context: event_time between 2023-01-15 and 2023-01-21",
        ),
        expected_memory_ids=("M1", "M2"),
        task_id="q1",
    )
    assert between.member_attributions[0].applicable_context[0].operator == (
        "semantic_match"
    )


def test_reviewer_ignores_self_relations_and_normalizes_attribution_roles():
    review = parse_review_en(
        EN_REVIEW.replace("## Relation M1, M2", "## Relation M1, M1").replace(
            "Participants: M1:member, M2:member",
            "Participants: M1:helpful, M2:redundant",
        ),
        expected_memory_ids=("M1", "M2"),
        task_id="q1",
    )

    assert review.relation_attributions == ()
    assert tuple(item.role for item in review.proposed_rules[0].participants) == (
        "member",
        "member",
    )


def test_reviewer_ignores_hallucinated_unselected_members_and_dependents():
    review = parse_review_en(
        EN_REVIEW,
        expected_memory_ids=("M1",),
        task_id="q1",
    )

    assert tuple(item.memory_id for item in review.member_attributions) == ("M1",)
    assert review.relation_attributions == ()
    assert review.proposed_rules == ()


def test_contextual_reviewer_uses_one_call_for_all_members_and_relations():
    model = SequenceModel([EN_REVIEW])
    review = SetContributionReviewer(model).review_contextual(
        _task(),
        _context(),
        (_bundle("M1"), _bundle("M2")),
        ReaderResult("finished in May", ("M1",), "M1 gives the time", "raw"),
        result_correct=True,
    )
    assert len(model.calls) == review.model_call_count == 1
    assert len(review.member_attributions) == 2
    assert len(review.proposed_rules) == 1
    assert "gold answers" in model.calls[0][0][0]["content"]
    assert "When did Alice finish?" in model.calls[0][0][1]["content"]


def test_rule_proposer_normalizes_ids_and_rejects_full_qa_leakage():
    review = parse_review_en(
        EN_REVIEW, expected_memory_ids=("M1", "M2"), task_id="q1"
    )
    proposer = SetRuleProposer()
    result = proposer.propose(
        review,
        task_id="q1",
        selected_memory_ids=("M1", "M2"),
        locale="en-US",
        forbidden_texts=("When did Alice finish?", "finished in May"),
    )
    assert result.rules[0].rule_id.startswith("rule-q1-")
    assert result.rules[0].status == "tentative"
    result_with_answer_in_nonpersisted_rationale = proposer.propose(
        replace(
            review,
            member_attributions=(
                replace(review.member_attributions[0], rationale="finished in May"),
                review.member_attributions[1],
            ),
        ),
        task_id="q1",
        selected_memory_ids=("M1", "M2"),
        locale="en-US",
        forbidden_texts=("finished in May",),
    )
    assert result_with_answer_in_nonpersisted_rationale.rules
    leaked = replace(
        review,
        member_attributions=(
            replace(review.member_attributions[0], usage_guidance="finished in May"),
            review.member_attributions[1],
        ),
    )
    quarantined_guidance = proposer.propose(
        leaked,
        task_id="q1",
        selected_memory_ids=("M1", "M2"),
        locale="en-US",
        forbidden_texts=("finished in May",),
    )
    assert quarantined_guidance.rules == ()
    leaked_rule = replace(
        review,
        proposed_rules=(
            replace(
                review.proposed_rules[0],
                task_scope=("finished in May",),
            ),
        ),
    )
    quarantined_scope = proposer.propose(
        leaked_rule,
        task_id="q1",
        selected_memory_ids=("M1", "M2"),
        locale="en-US",
        forbidden_texts=("finished in May",),
    )
    assert quarantined_scope.rules == ()


def test_rule_proposer_quarantines_single_member_combine_rules():
    review = parse_review_en(
        EN_REVIEW, expected_memory_ids=("M1", "M2"), task_id="q1"
    )
    single_member_combine = replace(
        review,
        proposed_rules=(
            replace(
                review.proposed_rules[0],
                participants=(review.proposed_rules[0].participants[0],),
                action="combine",
            ),
        ),
    )

    proposed = SetRuleProposer().propose(
        single_member_combine,
        task_id="q1",
        selected_memory_ids=("M1", "M2"),
        locale="en-US",
        forbidden_texts=(),
    )

    assert proposed.rules == ()


def test_rule_update_requires_local_validation_before_validated_status(tmp_path):
    review = parse_review_en(
        EN_REVIEW, expected_memory_ids=("M1", "M2"), task_id="q1"
    )
    policy = RuleUpdatePolicy(RuleConsolidator(UsageRuleStore(tmp_path / "tentative")))
    tentative = policy.update(
        review,
        task_id="q1",
        selected_memory_ids=("M1", "M2"),
        locale="en-US",
        forbidden_texts=("When did Alice finish?", "finished in May"),
    )
    assert tentative.written_rules[0].status == "tentative"

    evidence = ValidationEvidence(
        "v1",
        "deletion",
        "q1",
        ("M1", "M2"),
        _context().context_hash(),
        "supported",
        {"judge_delta": 1.0},
        ("reader",),
        ("judge",),
    )
    validated_policy = RuleUpdatePolicy(
        RuleConsolidator(UsageRuleStore(tmp_path / "validated"))
    )
    validated = validated_policy.update(
        review,
        task_id="q1",
        selected_memory_ids=("M1", "M2"),
        locale="en-US",
        forbidden_texts=("When did Alice finish?", "finished in May"),
        evidence=(evidence,),
    )
    assert validated.written_rules[0].status == "validated"
    assert validated.validation_ids == ("v1",)


def test_intervention_validator_builds_sparse_plans_and_scores_effects():
    review = parse_review_en(
        EN_REVIEW, expected_memory_ids=("M1", "M2"), task_id="q1"
    )
    pool = CandidatePool(
        "q1", (_bundle("M1"), _bundle("M2"), _bundle("M3")), 3, "rrf", "commit"
    )
    validator = RelationInterventionValidator(effect_threshold=0.01)
    plans = validator.build_plans(
        "q1", pool, ("M1", "M2"), review, addition_memory_ids=("M3",)
    )
    deletion = next(
        plan
        for plan in plans
        if plan.validation_type == "deletion" and plan.participant_memory_ids == ("M1",)
    )
    evidence = validator.assess(
        deletion,
        task_id="q1",
        context=_context(),
        baseline_metrics={"judge": 1.0},
        variant_metrics={"without_member": {"judge": 0.0}},
        reader_cache_keys=("r1",),
        judge_cache_keys=("j1",),
    )
    assert evidence.verdict == "supported"
    assert evidence.supported is True
    assert any(plan.validation_type == "addition" for plan in plans)
    assert len({plan.plan_id for plan in plans}) == len(plans)
