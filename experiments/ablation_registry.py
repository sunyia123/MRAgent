from __future__ import annotations

from dataclasses import dataclass

from experience_control.core.feature_flags import MethodFeatures


@dataclass(frozen=True)
class ExperimentCondition:
    condition_id: str
    display_name: str
    selection_policy: str
    features: MethodFeatures
    full_scale: bool = True


BASE = MethodFeatures(locale="en-US")

LONGMEMEVAL_CONDITIONS = (
    ExperimentCondition("no_history", "无历史经验回答", "no_history", BASE),
    ExperimentCondition("hybrid_top2", "混合检索前两项经验", "hybrid_top2", BASE),
    ExperimentCondition("hybrid_top4", "混合检索前四项经验", "hybrid_top4", BASE),
    ExperimentCondition(
        "token_matched_prefix",
        "逐题 token 匹配检索前缀",
        "token_matched_prefix",
        BASE,
    ),
    ExperimentCondition(
        "relation_blind_batch",
        "关系盲批量评分后选择",
        "relation_blind_batch",
        MethodFeatures(
            expose_relation_claims=False,
            use_set_verifier=False,
            use_usage_rules=False,
            allow_relation_expansion=False,
            persist_rules=False,
            locale="en-US",
        ),
    ),
    ExperimentCondition(
        "set_without_context",
        "不提供结构化环境的集合选择",
        "contextual_set_without_context",
        MethodFeatures(
            use_context_state=False,
            use_temporal_anchor=False,
            use_usage_rules=False,
            use_rule_conditions=False,
            use_set_verifier=False,
            allow_relation_expansion=False,
            persist_rules=False,
            locale="en-US",
        ),
    ),
    ExperimentCondition(
        "contextual_set",
        "任务—环境条件化集合选择",
        "contextual_set",
        MethodFeatures(use_set_verifier=False, locale="en-US"),
    ),
    ExperimentCondition(
        "contextual_verified",
        "增加关系感知集合验证",
        "contextual_set_verified",
        MethodFeatures(use_set_verifier=True, locale="en-US"),
    ),
    ExperimentCondition(
        "equal_call_relation_blind",
        "相同调用次数但不分析关系",
        "contextual_set_relation_blind_verification",
        MethodFeatures(use_set_verifier=True, locale="en-US"),
    ),
    ExperimentCondition(
        "official_evidence",
        "官方证据经验集",
        "offline_official_evidence",
        BASE,
    ),
    ExperimentCondition(
        "mragent_user_only",
        "原始 MRAgent 用户轮次模式",
        "independent_mragent_user_only",
        BASE,
    ),
    ExperimentCondition(
        "mragent_full_turn",
        "原始 MRAgent 完整角色轮次模式",
        "independent_mragent_full_turn",
        BASE,
    ),
)

MECHANISM_ABLATIONS = (
    ExperimentCondition(
        "without_context",
        "移除任务—环境状态",
        "contextual_set",
        MethodFeatures(use_context_state=False, use_set_verifier=False),
        False,
    ),
    ExperimentCondition(
        "without_time",
        "移除时间锚点",
        "contextual_set",
        MethodFeatures(use_temporal_anchor=False, use_set_verifier=False),
        False,
    ),
    ExperimentCondition(
        "without_relations",
        "隐藏经验关系",
        "contextual_set",
        MethodFeatures(expose_relation_claims=False, use_set_verifier=False),
        False,
    ),
    ExperimentCondition(
        "without_verifier",
        "关闭集合验证器",
        "contextual_set",
        MethodFeatures(use_set_verifier=False),
        False,
    ),
    ExperimentCondition(
        "without_minimal_set",
        "取消最小经验集约束",
        "contextual_set",
        MethodFeatures(enforce_minimal_set=False, use_set_verifier=False),
        False,
    ),
    ExperimentCondition(
        "permuted_candidate_order",
        "固定置换候选顺序",
        "contextual_set",
        MethodFeatures(permute_candidate_order=True, use_set_verifier=False),
        False,
    ),
)

BY_ID = {
    condition.condition_id: condition
    for condition in (*LONGMEMEVAL_CONDITIONS, *MECHANISM_ABLATIONS)
}

LOCOMO_CONDITIONS = (
    ExperimentCondition("no_writeback", "不进行反馈写回", "locomo_no_writeback", BASE),
    ExperimentCondition(
        "shared_feedback",
        "所有已选经验接受共同任务反馈",
        "locomo_shared_feedback",
        BASE,
    ),
    ExperimentCondition("numeric_priority", "只更新数值优先级", "locomo_numeric_priority", BASE),
    ExperimentCondition(
        "unconditional_rules",
        "写入无条件使用规则",
        "locomo_unconditional_rules",
        MethodFeatures(allow_relation_expansion=False, locale="en-US"),
    ),
    ExperimentCondition(
        "tentative_rules",
        "使用条件化临时规则",
        "locomo_tentative_rules",
        MethodFeatures(
            allow_relation_expansion=False,
            require_validated_rules=False,
            locale="en-US",
        ),
    ),
    ExperimentCondition(
        "validated_rules",
        "使用已验证条件化规则",
        "locomo_validated_rules",
        MethodFeatures(
            allow_relation_expansion=False,
            require_validated_rules=True,
            locale="en-US",
        ),
    ),
    ExperimentCondition(
        "validated_expansion",
        "已验证规则并扩展候选",
        "locomo_validated_expansion",
        MethodFeatures(
            allow_relation_expansion=True,
            require_validated_rules=True,
            locale="en-US",
        ),
    ),
    ExperimentCondition(
        "shuffled_bindings",
        "打乱规则成员和环境条件后写回",
        "locomo_shuffled_bindings",
        BASE,
    ),
)
BY_ID.update({condition.condition_id: condition for condition in LOCOMO_CONDITIONS})


__all__ = [
    "BASE",
    "BY_ID",
    "ExperimentCondition",
    "LONGMEMEVAL_CONDITIONS",
    "MECHANISM_ABLATIONS",
    "LOCOMO_CONDITIONS",
]
