import json

import pytest

from experience_control.core.config import SelectionConfig
from experience_control.core.models import CandidatePool, MemoryBundle, TaskBrief
from experience_control.selection.common import MarkdownParseFailure, SelectionRun
from experience_control.selection.controller import SelectionController
from experience_control.selection.pair_resolver import PairResolver
from experience_control.selection.pointwise import PointwiseSelector
from experience_control.selection.set_conditioned import SetConditionedSelector
from experience_control.selection.token_counter import fixed_token_count


class SequenceModel:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def chat_markdown(self, messages, *, temperature):
        self.calls.append((messages, temperature))
        return next(self.responses)


def bundle(memory_id):
    return MemoryBundle(
        memory_id,
        f"标题 {memory_id}",
        f"摘要 {memory_id}",
        None,
        ("S1",),
        (f"S1:{memory_id}",),
        (f"历史内容 {memory_id}",),
        retrieval_scores={"fusion": 88.0},
        metadata={
            "answer": "GOLD_SECRET",
            "evidence": "OFFICIAL_EVIDENCE_SECRET",
            "question_type": "TYPE_SECRET",
            "judge": "JUDGE_SECRET",
        },
    )


def task(unresolved=("仍需一项信息",)):
    return TaskBrief("q1", "确认事件", (), unresolved, (), None, "发生了什么？")


def pool(*memory_ids):
    candidates = tuple(bundle(memory_id) for memory_id in memory_ids)
    return CandidatePool("q1", candidates, len(candidates), "frozen", "commit")


def decision(action, *, target="无", continuation="是"):
    return (
        f"处理：{action}\n替换目标：{target}\n是否继续检查候选：{continuation}\n\n"
        "理由：\n具体判断依据。\n\n补全或修正的信息：新增信息\n仍缺信息：后续信息"
    )


def pair_decision(left, right, *, include=True, continuation="否"):
    action = "联合纳入" if include else "排除"
    ids = f"{left}, {right}" if include else "无"
    return (
        f"处理：{action}\n联合经验：{ids}\n是否继续检查候选：{continuation}\n\n"
        "理由：两条信息互补。\n解决的信息：时间与事件\n仍缺信息：无"
    )


def test_pointwise_never_exposes_current_set_or_eval_metadata_and_retries_replace():
    model = SequenceModel(
        [decision("替换", target="M-OLD"), decision("纳入")]
    )
    selector = PointwiseSelector(model)
    result = selector.decide(task(), bundle("M1"))
    first_prompt = model.calls[0][0][1]["content"]

    assert result.action == "纳入"
    assert result.model_call_count == 2
    assert result.raw_attempts[0].startswith("处理：替换")
    assert "M-OLD" not in first_prompt
    assert "GOLD_SECRET" not in first_prompt
    assert "OFFICIAL_EVIDENCE_SECRET" not in first_prompt
    assert "TYPE_SECRET" not in first_prompt
    assert "JUDGE_SECRET" not in first_prompt
    assert "88.0" not in first_prompt


def test_set_conditioned_replacement_target_must_exist_and_is_replayable():
    model = SequenceModel(
        [decision("替换", target="M-MISSING"), decision("替换", target="M1")]
    )
    selector = SetConditionedSelector(model)
    result = selector.decide(task(), (bundle("M1"),), bundle("M2"))
    prompt = model.calls[0][0][1]["content"]

    assert result.action == "替换"
    assert result.replacement_target_id == "M1"
    assert result.model_call_count == 2
    assert "# 当前已经选择的经验" in prompt
    assert "候选记忆 M1" in prompt


def test_parse_failure_is_explicit_after_at_most_two_retries():
    model = SequenceModel(["无效", "仍然无效", "还是无效"])
    with pytest.raises(MarkdownParseFailure) as exc_info:
        PointwiseSelector(model).decide(task(), bundle("M1"))

    assert len(exc_info.value.raw_attempts) == 3
    assert len(model.calls) == 3


@pytest.mark.parametrize(
    "pending,unresolved,sufficient,budget,expected",
    [
        (1, ("缺信息",), False, 6, "待组合候选不足两条"),
        (2, (), False, 6, "任务简报没有未解决信息"),
        (2, ("缺信息",), True, 6, "当前经验集已足够"),
        (2, ("缺信息",), False, 0, "组合检查预算已用尽"),
    ],
)
def test_pair_trigger_requires_every_online_condition(
    pending, unresolved, sufficient, budget, expected
):
    candidates = tuple(bundle(f"M{i}") for i in range(pending))
    triggered, reason = PairResolver.should_trigger(
        task(unresolved),
        candidates,
        current_set_sufficient=sufficient,
        remaining_pair_checks=budget,
    )
    assert triggered is False
    assert reason == expected


def test_pair_resolver_checks_only_six_pairs_from_top_four():
    responses = [pair_decision("M1", "M2", include=False, continuation="是")] * 6
    model = SequenceModel(responses)
    result = PairResolver(model).resolve(
        task(),
        (),
        tuple(bundle(f"M{i}") for i in range(1, 6)),
        current_set_sufficient=False,
        remaining_pair_checks=6,
        remaining_model_calls=6,
    )
    prompts = "\n".join(call[0][1]["content"] for call in model.calls)

    assert result.triggered is True
    assert len(result.decisions) == 6
    assert result.model_call_count == 6
    assert "候选记忆 M5" not in prompts


@pytest.mark.parametrize("reason", ["两条信息完全冗余。", "第二条包含会造成误导的旧状态。"])
def test_pair_resolver_excludes_redundant_or_misleading_pairs(reason):
    response = (
        "处理：排除\n联合经验：无\n是否继续检查候选：否\n\n"
        f"理由：{reason}\n解决的信息：无\n仍缺信息：时间"
    )
    result = PairResolver(SequenceModel([response])).resolve(
        task(),
        (),
        (bundle("M1"), bundle("M2")),
        current_set_sufficient=False,
        remaining_pair_checks=1,
        remaining_model_calls=1,
    )

    assert result.decisions[0].include_together is False
    assert result.decisions[0].reason == reason


def test_pair_aware_controller_applies_replace_and_joint_include_within_budgets():
    set_model = SequenceModel(
        [
            decision("纳入"),
            decision("替换", target="M1"),
            decision("待组合"),
            decision("待组合"),
        ]
    )
    pair_model = SequenceModel([pair_decision("M3", "M4")])
    frozen_pool = pool("M1", "M2", "M3", "M4")
    before = frozen_pool.to_dict()
    controller = SelectionController(
        SelectionConfig(
            mode="pair_aware",
            max_candidates=4,
            max_selected_items=3,
            max_selected_tokens=3,
            max_model_calls=10,
            max_pair_checks=6,
        ),
        set_conditioned_selector=SetConditionedSelector(set_model),
        pair_resolver=PairResolver(pair_model),
        token_counter=lambda _: 1,
    )
    result = controller.run(task(), frozen_pool)

    assert tuple(item.memory_id for item in result.selected_bundles) == (
        "M2",
        "M3",
        "M4",
    )
    assert result.replacements[0].removed_memory_id == "M1"
    assert result.pending_candidate_ids == ()
    assert result.pair_check_count == 1
    assert result.model_call_count == 5
    assert result.selected_token_count == 3
    assert frozen_pool.to_dict() == before
    assert result.candidate_pool_digest
    replayed = SelectionRun.from_dict(json.loads(json.dumps(result.to_dict())))
    assert replayed == result


def test_pair_aware_controller_does_not_trigger_after_selector_marks_set_sufficient():
    set_model = SequenceModel(
        [
            decision("待组合"),
            decision("待组合"),
            decision("纳入", continuation="否"),
        ]
    )
    pair_model = SequenceModel([])
    controller = SelectionController(
        SelectionConfig(
            mode="pair_aware",
            max_candidates=3,
            max_selected_items=3,
            max_selected_tokens=3,
            max_model_calls=10,
        ),
        set_conditioned_selector=SetConditionedSelector(set_model),
        pair_resolver=PairResolver(pair_model),
        token_counter=lambda _: 1,
    )

    result = controller.run(task(), pool("M1", "M2", "M3"))

    assert result.pair_run.triggered is False
    assert result.pair_run.trigger_reason == "当前经验集已足够"
    assert pair_model.calls == []


@pytest.mark.parametrize("mode", ["pointwise", "call_budget_control"])
def test_pointwise_modes_obey_total_model_call_budget(mode):
    model = SequenceModel(["无效", decision("纳入"), decision("纳入")])
    controller = SelectionController(
        SelectionConfig(
            mode=mode,
            max_model_calls=2,
            max_selected_tokens=10,
            max_selected_items=4,
        ),
        pointwise_selector=PointwiseSelector(model),
        token_counter=lambda _: 1,
    )
    result = controller.run(task(), pool("M1", "M2"))

    assert tuple(item.memory_id for item in result.selected_bundles) == ("M1",)
    assert result.model_call_count == 2
    assert result.stop_reason == "model_call_budget"
    assert len(model.calls) == 2


def test_similarity_topk_uses_frozen_order_without_model_calls():
    result = SelectionController(
        SelectionConfig(
            mode="similarity_topk",
            similarity_top_k=2,
            max_selected_items=2,
            max_selected_tokens=2,
        ),
        token_counter=lambda _: 1,
    ).run(task(), pool("M1", "M2", "M3"))

    assert tuple(item.memory_id for item in result.selected_bundles) == ("M1", "M2")
    assert result.model_call_count == 0
    assert result.stop_reason == "similarity_topk_complete"


def test_fixed_token_budget_counter_is_deterministic_for_chinese_and_latin():
    assert fixed_token_count("访问 March2023!") == 2 + 3 + 1
    assert fixed_token_count("访问 March2023!") == fixed_token_count("访问 March2023!")
