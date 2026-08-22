from experience_control.core.config import SelectionConfig
from experience_control.core.models import CandidatePool, MemoryBundle, OnlineTask
from experience_control.selection.nested import (
    IndependentSelector,
    build_static_task,
    derive_l5_l6,
    run_l3,
    run_l4,
)
from experience_control.selection.set_conditioned import SetConditionedSelector


class SequenceModel:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def chat_markdown(self, messages, *, temperature):
        self.calls.append(messages)
        return next(self.responses)


def bundle(index):
    return MemoryBundle(
        memory_id=f"RT-D1-{index}",
        title=f"turn {index}",
        summary=f"fact {index}",
        timestamp="2024-01-01",
        source_session_ids=("D1",),
        source_turn_ids=(f"D1:{index}",),
        source_texts=(f"fact {index}",),
    )


def pool(count=4):
    return CandidatePool(
        "q1", tuple(bundle(index) for index in range(1, count + 1)), count, "rrf", "raw"
    )


def task():
    return OnlineTask("q1", "q1", "What happened?", "2024-02-01", ())


def independent(label):
    return f"独立判断：{label}\n理由：只根据当前单条经验判断。"


def incremental(action, *, target="无", continuation="是"):
    return (
        f"处理：{action}\n替换目标：{target}\n是否继续检查候选：{continuation}\n\n"
        "理由：相对当前经验集的新增贡献。\n"
        "补全或修正的信息：新增事实。\n仍缺信息：未知。"
    )


def test_l3_uses_one_static_task_and_never_exposes_selected_or_other_candidates():
    model = SequenceModel(
        [
            independent("独立充分"),
            independent("可能需要组合"),
            independent("排除"),
            independent("独立充分"),
        ]
    )
    config = SelectionConfig(
        mode="pointwise",
        max_candidates=4,
        max_selected_items=4,
        max_selected_tokens=10000,
    )
    static = build_static_task(task(), max_selected_items=4)

    result = run_l3(static, pool(), IndependentSelector(model), config)

    assert result["selected_memory_ids"] == ["RT-D1-1", "RT-D1-4"]
    assert result["pending_candidate_ids"] == ["RT-D1-2"]
    assert result["model_call_count"] == 4
    for index, call in enumerate(model.calls, start=1):
        prompt = call[1]["content"]
        assert "只填写以下三项中的一项" in prompt
        assert "当前已经选择的经验" not in prompt
        assert f"fact {index}" in prompt
        assert all(
            f"fact {other}" not in prompt
            for other in range(1, 5)
            if other != index
        )


def test_l4_exposes_current_set_without_task_brief_updates():
    model = SequenceModel(
        [
            incremental("纳入"),
            incremental("待组合"),
            incremental("待组合"),
        ]
    )
    config = SelectionConfig(
        mode="set_conditioned",
        max_candidates=3,
        max_selected_items=4,
        max_selected_tokens=10000,
    )
    static = build_static_task(task(), max_selected_items=4)

    result = run_l4(static, pool(3), SetConditionedSelector(model), config)

    assert [bundle.memory_id for bundle in result.selected_bundles] == ["RT-D1-1"]
    assert result.pending_candidate_ids == ("RT-D1-2", "RT-D1-3")
    assert result.final_task_brief is static
    assert result.model_call_count == 3
    assert "RT-D1-1" not in model.calls[0][1]["content"].split("# 新候选经验")[0]
    assert "RT-D1-1" in model.calls[1][1]["content"].split("# 新候选经验")[0]


def test_l5_l6_reuse_l4_and_make_one_matched_extra_call_each():
    l4_model = SequenceModel(
        [
            incremental("纳入"),
            incremental("待组合"),
            incremental("待组合"),
        ]
    )
    config = SelectionConfig(
        mode="set_conditioned",
        max_candidates=3,
        max_selected_items=4,
        max_selected_tokens=10000,
    )
    static = build_static_task(task(), max_selected_items=4)
    candidate_pool = pool(3)
    l4 = run_l4(static, candidate_pool, SetConditionedSelector(l4_model), config)
    pair_model = SequenceModel(
        [
            "最佳联合经验：RT-D1-2, RT-D1-3\n"
            "理由：两条经验互补。\n联合后补足的信息：完整事件。"
        ]
    )
    control_model = SequenceModel(
        ["补充经验：RT-D1-2\n理由：单条复核有效。\n复核结论：补充单一事实。"]
    )

    l5, l6 = derive_l5_l6(
        static,
        candidate_pool,
        l4,
        pair_model=pair_model,
        control_model=control_model,
        config=config,
    )

    assert len(l4_model.calls) == 3
    assert len(pair_model.calls) == len(control_model.calls) == 1
    assert "RT-D1-2 + RT-D1-3" in pair_model.calls[0][1]["content"]
    assert l5.extra_model_call_count == l6.extra_model_call_count == 1
    assert l5.extra_trace["candidate_ids"] == l6.extra_trace["candidate_ids"]
    assert [bundle.memory_id for bundle in l5.selected_bundles] == [
        "RT-D1-1",
        "RT-D1-2",
        "RT-D1-3",
    ]
    assert [bundle.memory_id for bundle in l6.selected_bundles] == [
        "RT-D1-1",
        "RT-D1-2",
    ]


def test_l5_l6_make_no_calls_when_l4_has_fewer_than_two_pending():
    config = SelectionConfig(
        mode="set_conditioned",
        max_candidates=2,
        max_selected_items=4,
        max_selected_tokens=10000,
    )
    static = build_static_task(task(), max_selected_items=4)
    candidate_pool = pool(2)
    l4 = run_l4(
        static,
        candidate_pool,
        SetConditionedSelector(
            SequenceModel([incremental("纳入"), incremental("待组合")])
        ),
        config,
    )
    pair_model = SequenceModel([])
    control_model = SequenceModel([])

    l5, l6 = derive_l5_l6(
        static,
        candidate_pool,
        l4,
        pair_model=pair_model,
        control_model=control_model,
        config=config,
    )

    assert l5.selected_bundles == l6.selected_bundles == l4.selected_bundles
    assert l5.extra_model_call_count == l6.extra_model_call_count == 0
    assert pair_model.calls == control_model.calls == []
