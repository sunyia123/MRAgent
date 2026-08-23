import json

from experience_control.reporting.change_log import record_change
from experience_control.reporting.api_cost import write_api_cost_report
from experience_control.reporting.cross_dataset import write_cross_dataset_report
from experience_control.reporting.locomo_conditional_rules import (
    write_locomo_conditional_report,
)
from experiments.ablation_registry import LOCOMO_CONDITIONS


def _write_rows(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def _method(correct=True):
    return {"judge": {"correct": correct}}


def test_change_log_is_atomic_and_deduplicates_identical_events(tmp_path):
    report = tmp_path / "live" / "change_log.md"
    kwargs = {
        "event_type": "formal_run_commit",
        "commit": "a" * 40,
        "config_hash": "config",
        "detail": "LongMemEval development formal entry selected",
    }

    record_change(report, **kwargs)
    record_change(report, **kwargs)
    record_change(
        report,
        event_type="configuration_frozen",
        commit="a" * 40,
        config_hash="config",
        detail="LongMemEval development configuration frozen",
    )

    text = report.read_text(encoding="utf-8")
    assert text.startswith("# 科研运行变更记录")
    assert text.count("<!-- change:") == 2
    assert text.count("formal_run_commit") == 1


def test_api_cost_report_keeps_evidence_target_and_provider_cost(tmp_path):
    root = tmp_path / "run"
    _write_rows(
        root / "usage.jsonl",
        [
            {
                "task_id": "q1",
                "role": "selector",
                "evidence_target": "集合选择主结果",
                "request_count": 1,
                "prompt_tokens": 10,
                "completion_tokens": 2,
                "retries": 0,
                "latency_seconds": 0.2,
                "cost_cny": 0.125,
            }
        ],
    )

    report = write_api_cost_report(
        roots=(("正式选择实验", root),),
        report_path=tmp_path / "cost.md",
    ).read_text(encoding="utf-8")

    assert "论文证据职责" in report
    assert "集合选择主结果" in report
    assert "供应商费用（元）" in report
    assert "0.1250" in report


def test_locomo_report_does_not_claim_expansion_without_validated_execution(
    tmp_path,
):
    target = {
        "judge": {"correct": True, "cached": False},
        "reader": {"cached": False},
        "selected_memory_ids": [],
        "expanded_memory_ids": [],
        "metrics": {"rule_expansion_candidate_hit": None, "answer_f1": 1.0},
        "artifact_trace": {"matched_rules": []},
    }
    conditions = {
        condition.condition_id: {
            name: dict(target) for name in ("matched", "mismatched", "unrelated")
        }
        for condition in LOCOMO_CONDITIONS
    }
    config = {
        "manifest": "manifests/locomo_conditional_transfer_chains.json",
        "manifest_hash": "manifest",
        "config": {"model_id": "model", "temperature": 0.1},
        "prompt_versions": {"selector": "v1"},
    }
    _write_rows(
        tmp_path / "locomo" / "results.jsonl",
        [
            {
                "status": "complete",
                "protocol": "locomo-conditional-rules-v2",
                "conversation_id": "conv-1",
                "chain_id": "chain-1",
                "git_commit": "a" * 40,
                "config_hash": "config",
                "config": config,
                "source_rules": [],
                "source_review": {"member_attributions": []},
                "source_review_cache": None,
                "validation_evidence": [],
                "validated_rules": [],
                "conditions": conditions,
                "api_usage": [],
            }
        ],
    )

    report = write_locomo_conditional_report(
        output_root=tmp_path / "locomo",
        report_path=tmp_path / "locomo.md",
        expected_conversations=1,
    ).read_text(encoding="utf-8")

    assert "匹配到已验证 combine 规则的目标任务：0" in report
    assert "实际发生候选扩展的目标任务：0" in report
    assert "候选扩展研究问题不能从本次结果识别" in report
    assert "以 conversation 为聚类单位的 Bootstrap 区间" in report


def test_cross_dataset_report_contains_required_research_metadata(tmp_path):
    commit = "a" * 40
    usage = [{
        "role": "reader", "request_count": 1, "prompt_tokens": 10,
        "completion_tokens": 5, "retries": 0, "latency_seconds": 0.2,
    }]
    selection_config = {
        "manifest": "manifests/longmemeval_test_440.json",
        "manifest_hash": "selection-manifest",
        "config": {"model_id": "model", "temperature": 0.1},
        "prompt_versions": {"selector": "v1"},
    }
    selection = [
        {
            "status": "complete",
            "protocol": "longmemeval-contextual-rules-v1",
            "task_id": f"q{index}",
            "git_commit": commit,
            "config_hash": "selection-config",
            "config": selection_config,
            "candidate_diagnostic": {"candidate_hit_at_12": index != 0},
            "methods": {
                "hybrid_top4": _method(),
                "relation_blind_batch": _method(),
                "contextual_set": _method(correct=index != 1),
                "contextual_verified": _method(),
                "equal_call_relation_blind": _method(),
            },
            "api_usage": usage,
        }
        for index in range(440)
    ]
    attribution_config = {
        "audit_manifest": "manifests/longmemeval_set_contribution_120.json",
        "audit_manifest_hash": "attribution-manifest",
        "config": {"model_id": "model", "temperature": 0.1},
        "prompt_versions": {"reviewer": "v1"},
    }
    attribution = [
        {
            "status": "complete",
            "protocol": "longmemeval-contextual-attribution-v1",
            "task_id": f"q{index}",
            "git_commit": commit,
            "config_hash": "attribution-config",
            "config": attribution_config,
            "validation_evidence": [{"supported": index != 0}],
            "api_usage": usage,
        }
        for index in range(120)
    ]
    locomo_config = {
        "manifest": "manifests/locomo_conditional_transfer_chains.json",
        "manifest_hash": "locomo-manifest",
        "config": {"model_id": "model", "temperature": 0.1},
        "prompt_versions": {"selector": "v1"},
    }
    targets = {
        "matched": {"judge": {"correct": True}},
        "mismatched": {"judge": {"correct": False}},
        "unrelated": {"judge": {"correct": False}},
    }
    locomo = [
        {
            "status": "complete",
            "protocol": "locomo-conditional-rules-v2",
            "conversation_id": f"conv-{index}",
            "chain_id": f"chain-{index}",
            "git_commit": commit,
            "config_hash": "locomo-config",
            "config": locomo_config,
            "conditions": {
                "no_writeback": targets,
                "validated_rules": targets,
            },
            "api_usage": usage,
        }
        for index in range(8)
    ]
    selection_root = tmp_path / "selection"
    attribution_root = tmp_path / "attribution"
    locomo_root = tmp_path / "locomo"
    _write_rows(selection_root / "results.jsonl", selection)
    _write_rows(attribution_root / "results.jsonl", attribution)
    _write_rows(locomo_root / "results.jsonl", locomo)

    report = write_cross_dataset_report(
        longmemeval_root=selection_root,
        attribution_root=attribution_root,
        locomo_root=locomo_root,
        report_path=tmp_path / "report.md",
    ).read_text(encoding="utf-8")

    assert "研究问题" in report
    assert "longmemeval_test_440.json" in report
    assert "Prompt 版本" in report
    assert "API 调用对应的论文证据" in report
    assert "典型案例与失败类型" in report
    assert "当前结果能够支持的结论" in report
