from dataclasses import replace

import pytest

from adapters.context.longmemeval import LongMemEvalContextAdapter
from experience_control.context import ContextBuilder
from experience_control.core.feature_flags import MethodFeatures
from experience_control.core.models import CandidatePool, MemoryBundle, OnlineTask
from experience_control.core.usage_rules import (
    ConditionalUsageRule,
    RuleCondition,
    RuleParticipant,
)
from experience_control.pipeline import ContextualSelectionPipeline
from experience_control.selection.contextual_set_selector import ContextualSetSelector
from experience_control.selection.contextual_set_verifier import ContextualSetVerifier
from experience_control.selection.common import MarkdownParseError
from experience_control.selection.relation_blind_set_control import (
    RelationBlindSetControl,
)
from experience_control.selection.token_counter import fixed_token_count
from experience_control.rendering.memory_card import render_memory_card
from experience_control.selection.set_parser_en import (
    parse_selection_en,
    parse_verification_en,
)
from experience_control.selection.set_parser_zh import parse_selection_zh


class SequenceModel:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def chat_markdown(self, messages, *, temperature):
        self.calls.append((messages, temperature))
        return self.responses.pop(0)


class UnusedModel:
    def chat_markdown(self, messages, *, temperature):
        raise AssertionError("model must not be called")


def _task() -> OnlineTask:
    return OnlineTask(
        "q1",
        "q1",
        "When did Alice finish the project?",
        "2026-08-23",
        (),
    )


def _bundle(index: int) -> MemoryBundle:
    return MemoryBundle(
        f"M{index}",
        f"title {index}",
        f"fact {index}",
        "2026-01-01",
        ("D1",),
        (f"D1:{index}",),
        (f"fact {index}",),
        retrieval_scores={"rrf": 1.0 / index},
    )


def _pool(count=3, candidate_k=None) -> CandidatePool:
    candidates = tuple(_bundle(index) for index in range(1, count + 1))
    return CandidatePool("q1", candidates, candidate_k or count, "rrf", "commit")


EN_SELECTION = """## Final experience set
- M1
- M2

## Sufficiency
sufficient

## Confidence
0.82

## Unique contribution of each selected experience
- M1: supplies the completion time
- M2: supplies the completion outcome

## Relation claims
- participants: M1, M2 | relation: complementary | confidence: 0.80 | conditions: task_intent eq temporal | rationale: the facts cover time and outcome

## Matched rule IDs used
- None

## Missing information
- None

## Recommend verification
yes

## Verification reason
Multiple experiences were selected.
"""

ZH_SELECTION = """## 最终经验集合
- M1
- M2

## 集合充分性
充分

## 选择置信度
0.82

## 每条入选经验的独有贡献
- M1：提供完成时间
- M2：提供完成结果

## 关系声明
- 成员：M1, M2 | 关系：互补 | 置信度：0.80 | 条件：task_intent eq temporal | 依据：共同覆盖时间和结果

## 采用的规则 ID
- 无

## 仍缺信息
- 无

## 建议集合验证
是

## 验证原因
选择了多条经验。
"""

EN_VERIFICATION = """## Verification conclusion
revise

## Final experience set
- M1

## Removed experiences
- M2

## Added experiences
- None

## Replacements
- None

## Relation claims
- None

## Sufficiency
sufficient

## Confidence
0.90

## Missing information
- None
"""

EN_VERIFICATION_WITH_DERIVED_REMOVAL = """## Verification conclusion
revise

## Final experience set
- M1

## Removed experiences
- None

## Added experiences
- None

## Replacements
- None

## Relation claims
- None

## Sufficiency
sufficient

## Confidence
0.90

## Missing information
- None
"""

EN_BLIND = """## Experience M1
Score: 3
Rationale: independently sufficient

## Experience M2
Score: 1
Rationale: relevant but incomplete

## Experience M3
Score: 0
Rationale: irrelevant
"""


def test_bilingual_parsers_return_the_same_internal_contract():
    kwargs = {
        "candidates": _pool().candidates,
        "matched_rule_ids": (),
        "max_selected_memories": 4,
        "max_selected_tokens": 10000,
        "max_relation_claims": 4,
    }
    english = parse_selection_en(EN_SELECTION, **kwargs)
    chinese = parse_selection_zh(ZH_SELECTION, **kwargs)
    assert english.selected_memory_ids == chinese.selected_memory_ids == ("M1", "M2")
    assert english.sufficiency == chinese.sufficiency == "sufficient"
    assert english.unique_contributions[0][0] == "M1"
    assert english.relation_claims[0].relation_type == chinese.relation_claims[0].relation_type == "complementary"
    assert english.relation_claims[0].context_conditions == chinese.relation_claims[0].context_conditions


def test_relation_claims_preserve_free_text_conditions_without_rejecting_the_set():
    selection = parse_selection_en(
        EN_SELECTION.replace("task_intent eq temporal", "same event"),
        candidates=_pool().candidates,
        matched_rule_ids=(),
        max_selected_memories=4,
        max_selected_tokens=10000,
        max_relation_claims=4,
    )
    verification = parse_verification_en(
        EN_VERIFICATION.replace(
            "## Relation claims\n- None",
            "## Relation claims\n"
            "- participants: M1, M2 | relation: complementary | confidence: 0.80 "
            "| conditions: same_gift_same_price | rationale: the facts refer to the same gift",
        ),
        candidates=_pool().candidates,
        initial_memory_ids=("M1", "M2"),
        max_selected_memories=4,
        max_selected_tokens=10000,
        max_relation_claims=4,
    )

    assert selection.relation_claims[0].context_conditions == (
        RuleCondition("relation_context", "semantic_match", "same event"),
    )
    assert verification.relation_claims[0].context_conditions == (
        RuleCondition(
            "relation_context", "semantic_match", "same_gift_same_price"
        ),
    )


def test_english_relation_claim_normalizes_conflict_noun():
    result = parse_selection_en(
        EN_SELECTION.replace("relation: complementary", "relation: conflict"),
        candidates=_pool().candidates,
        matched_rule_ids=(),
        max_selected_memories=4,
        max_selected_tokens=10000,
        max_relation_claims=4,
    )

    assert result.relation_claims[0].relation_type == "conflicting"


def test_verifier_derives_an_omitted_removal_from_the_final_set():
    result = parse_verification_en(
        EN_VERIFICATION_WITH_DERIVED_REMOVAL,
        candidates=_pool().candidates,
        initial_memory_ids=("M1", "M2"),
        max_selected_memories=4,
        max_selected_tokens=10000,
        max_relation_claims=4,
    )

    assert result.selected_memory_ids == ("M1",)
    assert result.removed_memory_ids == ("M2",)
    assert result.added_memory_ids == ()


def test_verifier_derives_conclusion_from_the_final_set():
    revised = parse_verification_en(
        EN_VERIFICATION.replace("revise", "keep", 1),
        candidates=_pool().candidates,
        initial_memory_ids=("M1", "M2"),
        max_selected_memories=4,
        max_selected_tokens=10000,
        max_relation_claims=4,
    )
    unchanged = parse_verification_en(
        EN_VERIFICATION_WITH_DERIVED_REMOVAL.replace(
            "## Final experience set\n- M1",
            "## Final experience set\n- None",
        ),
        candidates=_pool().candidates,
        initial_memory_ids=(),
        max_selected_memories=4,
        max_selected_tokens=10000,
        max_relation_claims=4,
    )

    assert revised.conclusion == "revise"
    assert unchanged.conclusion == "keep"


def test_contextual_selector_and_verifier_each_use_at_most_one_call():
    context = ContextBuilder(LongMemEvalContextAdapter()).build(_task())
    selector_model = SequenceModel([EN_SELECTION])
    selector = ContextualSetSelector(selector_model).select(
        _task(), context, _pool(), (), max_selected_tokens=10000
    )
    verifier_model = SequenceModel([EN_VERIFICATION])
    verifier = ContextualSetVerifier(verifier_model).verify(
        _task(), context, _pool(), (), selector, max_selected_tokens=10000
    )
    assert selector.model_call_count == verifier.model_call_count == 1
    assert selector.verification_reasons == (
        "selected_multiple",
        "relation_declared",
        "model_recommended",
    )
    assert [bundle.memory_id for bundle in verifier.selected_bundles] == ["M1"]
    assert len(selector_model.calls) == len(verifier_model.calls) == 1
    assert "gold answers" in selector.contract.system_prompt
    assert "fact 1" in verifier.contract.user_prompt
    assert "fact 2" in verifier.contract.user_prompt


def test_contextual_selector_uses_the_public_contract_renderer():
    context = ContextBuilder(LongMemEvalContextAdapter()).build(_task())
    expected = ContextualSetSelector.render_contract(
        _task(),
        context,
        _pool(),
        (),
        max_selected_memories=4,
        max_selected_tokens=10000,
        max_relation_claims=4,
        require_minimal_set=True,
    )
    actual = ContextualSetSelector(SequenceModel([EN_SELECTION])).select(
        _task(), context, _pool(), (), max_selected_tokens=10000
    )

    assert actual.contract == expected


def test_verifier_retains_the_initial_set_when_every_retry_exceeds_item_budget():
    selection_response = EN_SELECTION.replace(
        "- M2\n\n## Sufficiency",
        "- M2\n- M3\n- M4\n\n## Sufficiency",
    ).replace(
        "- M2: supplies the completion outcome",
        "- M2: supplies the completion outcome\n"
        "- M3: supplies the first constraint\n"
        "- M4: supplies the second constraint",
    )
    over_budget = EN_VERIFICATION.replace(
        "- M1\n\n## Removed experiences",
        "- M1\n- M2\n- M3\n- M4\n- M5\n\n## Removed experiences",
    ).replace("- M2\n\n## Added experiences", "- None\n\n## Added experiences")
    context = ContextBuilder(LongMemEvalContextAdapter()).build(_task())
    pool = _pool(count=5)
    base = ContextualSetSelector(SequenceModel([selection_response])).select(
        _task(),
        context,
        pool,
        (),
        max_selected_memories=4,
        max_selected_tokens=10000,
    )
    model = SequenceModel([over_budget, over_budget, over_budget])

    verified = ContextualSetVerifier(model).verify(
        _task(),
        context,
        pool,
        (),
        base,
        max_selected_memories=4,
        max_selected_tokens=10000,
    )

    assert verified.triggered is True
    assert verified.fallback_reason == "over_budget_retained_initial_set"
    assert verified.result.conclusion == "keep"
    assert verified.result.selected_memory_ids == ("M1", "M2", "M3", "M4")
    assert verified.model_call_count == 3
    assert len(model.calls) == 3


def test_explicit_model_recommendation_triggers_the_optional_verifier():
    response = """## Final experience set
- M1

## Sufficiency
sufficient

## Confidence
0.90

## Unique contribution of each selected experience
- M1: supplies the exact time

## Relation claims
- None

## Matched rule IDs used
- None

## Missing information
- None

## Recommend verification
yes

## Verification reason
Check whether the temporal scope is exact.
"""
    context = ContextBuilder(LongMemEvalContextAdapter()).build(_task())
    selection = ContextualSetSelector(SequenceModel([response])).select(
        _task(), context, _pool(), (), max_selected_tokens=10000
    )

    assert selection.verification_reasons == ("model_recommended",)


def test_english_selection_budget_uses_the_rendered_english_cards():
    candidates = _pool().candidates
    english_budget = sum(
        fixed_token_count(render_memory_card(bundle, locale="en-US"))
        for bundle in candidates[:2]
    )
    chinese_budget = sum(
        fixed_token_count(render_memory_card(bundle, locale="zh-CN"))
        for bundle in candidates[:2]
    )
    assert english_budget > chinese_budget

    with pytest.raises(MarkdownParseError, match="token budget"):
        parse_selection_en(
            EN_SELECTION,
            candidates=candidates,
            matched_rule_ids=(),
            max_selected_memories=4,
            max_selected_tokens=chinese_budget,
            max_relation_claims=4,
        )


def test_relation_blind_control_uses_the_same_programmatic_trigger():
    context = ContextBuilder(LongMemEvalContextAdapter()).build(_task())
    selector = ContextualSetSelector(SequenceModel([EN_SELECTION])).select(
        _task(), context, _pool(), (), max_selected_tokens=10000
    )
    control = RelationBlindSetControl(SequenceModel([EN_BLIND])).verify(
        _task(), context, _pool(), selector, max_selected_tokens=10000
    )
    assert control.triggered is True
    assert control.trigger_reasons == selector.verification_reasons
    assert control.model_call_count == 1
    assert [bundle.memory_id for bundle in control.selected_bundles] == ["M1"]
    prompt = control.contract.system_prompt + control.contract.user_prompt
    assert "do not analyze relations" in prompt
    assert "Temporal anchor" not in prompt


def test_only_validated_combine_rules_expand_candidates():
    context = ContextBuilder(LongMemEvalContextAdapter()).build(_task())
    base_pool = _pool(2, candidate_k=2)
    ranked = _pool(3).candidates
    rule = ConditionalUsageRule(
        "r1",
        (RuleParticipant("M1"), RuleParticipant("M3")),
        "combine",
        (RuleCondition("task_intent", "eq", "temporal"),),
        ("longmemeval",),
        0.9,
        1,
        0,
        "validated",
        None,
        None,
        ("source",),
        ("validation",),
        1,
    )
    pipeline = ContextualSelectionPipeline(
        ContextualSetSelector(UnusedModel()),
        ContextualSetVerifier(UnusedModel()),
        candidate_k=2,
    )
    validated = pipeline.prepare(
        context,
        base_pool,
        (rule,),
        features=MethodFeatures(),
        ranked_candidates=ranked,
    )
    tentative = pipeline.prepare(
        context,
        base_pool,
        (replace(rule, status="tentative"),),
        features=MethodFeatures(),
        ranked_candidates=ranked,
    )
    assert [bundle.memory_id for bundle in validated.candidate_pool.candidates] == ["M1", "M3"]
    assert validated.expanded_memory_ids == ("M3",)
    assert [bundle.memory_id for bundle in tentative.candidate_pool.candidates] == ["M1", "M2"]
    assert tentative.expanded_memory_ids == ()


def test_context_and_time_ablations_share_the_same_pipeline():
    context = ContextBuilder(LongMemEvalContextAdapter()).build(_task())
    pipeline = ContextualSelectionPipeline(
        ContextualSetSelector(UnusedModel()),
        ContextualSetVerifier(UnusedModel()),
        candidate_k=3,
    )
    prepared = pipeline.prepare(
        context,
        _pool(),
        (),
        features=MethodFeatures(use_context_state=False, use_temporal_anchor=False),
    )
    assert prepared.context.environment_features == {}
    assert prepared.context.agent_features == {}
    assert prepared.context.temporal_anchor is None
    assert prepared.context.task_intent == "unspecified"


def test_minimality_and_candidate_order_ablations_change_only_declared_inputs():
    context = ContextBuilder(LongMemEvalContextAdapter()).build(_task())
    model = SequenceModel([EN_SELECTION])
    selection = ContextualSetSelector(model).select(
        _task(),
        context,
        _pool(),
        (),
        max_selected_tokens=10000,
        require_minimal_set=False,
    )
    assert "minimality is disabled" in selection.contract.user_prompt

    pipeline = ContextualSelectionPipeline(
        ContextualSetSelector(UnusedModel()),
        ContextualSetVerifier(UnusedModel()),
        candidate_k=3,
    )
    prepared = pipeline.prepare(
        context,
        _pool(),
        (),
        features=MethodFeatures(permute_candidate_order=True),
    )
    assert [
        bundle.memory_id for bundle in prepared.candidate_pool.candidates
    ] == ["M3", "M2", "M1"]
