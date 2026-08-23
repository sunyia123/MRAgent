import json

from experience_control.reporting.change_log import record_change
from experience_control.reporting.cross_dataset import write_cross_dataset_report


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
            "protocol": "locomo-conditional-rules-v1",
            "conversation_id": f"conv-{index}",
            "chain_id": f"chain-{index}",
            "git_commit": commit,
            "config_hash": "locomo-config",
            "config": locomo_config,
            "conditions": {
                "no_writeback": targets,
                "conditional_rules": targets,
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
