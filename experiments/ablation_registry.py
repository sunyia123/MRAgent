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
    ExperimentCondition("hybrid_top4", "混合检索前四项经验", "hybrid_top4", BASE),
    ExperimentCondition("mragent", "原始 MRAgent 系统", "independent_mragent", BASE),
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
        "without_rule_conditions",
        "删除规则环境条件",
        "contextual_set",
        MethodFeatures(use_rule_conditions=False, use_set_verifier=False),
        False,
    ),
    ExperimentCondition(
        "without_relation_expansion",
        "禁止规则关系扩展候选",
        "contextual_set",
        MethodFeatures(allow_relation_expansion=False, use_set_verifier=False),
        False,
    ),
    ExperimentCondition(
        "validated_rules_only",
        "只执行已验证规则",
        "contextual_set",
        MethodFeatures(require_validated_rules=True, use_set_verifier=False),
        False,
    ),
)

BY_ID = {
    condition.condition_id: condition
    for condition in (*LONGMEMEVAL_CONDITIONS, *MECHANISM_ABLATIONS)
}

LOCOMO_CONDITIONS = (
    ExperimentCondition("no_writeback", "不进行反馈写回", "locomo_no_writeback", BASE),
    ExperimentCondition("numeric_priority", "只更新数值优先级", "locomo_numeric_priority", BASE),
    ExperimentCondition("unconditional_rules", "写入无条件使用规则", "locomo_unconditional_rules", BASE),
    ExperimentCondition("conditional_rules", "写入带环境条件的使用规则", "locomo_conditional_rules", BASE),
    ExperimentCondition(
        "conditional_expansion",
        "条件化规则进一步扩展候选",
        "locomo_conditional_expansion",
        MethodFeatures(allow_relation_expansion=True, locale="en-US"),
    ),
    ExperimentCondition(
        "nonpersistent_rules",
        "生成相同规则但不持久化",
        "locomo_nonpersistent_rules",
        MethodFeatures(persist_rules=False, locale="en-US"),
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
