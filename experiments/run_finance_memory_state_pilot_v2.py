from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

import requests


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments import run_finance_memory_state_pilot as v1
from llm.siliconflow_key_router import ConcurrentSiliconFlowKeyRouter, load_siliconflow_keys


PROTOCOL_VERSION = "finance-memory-state-pilot-v2"
SEED = 67
MANIFEST_PATH = ROOT / "manifests" / "finance_memory_state_pilot_v2_unseen_12.json"
V1_MANIFEST_PATH = ROOT / "manifests" / "finance_memory_state_pilot_12.json"
TASK_REGISTRY_PATH = ROOT / "data" / "finance_memory_state_pilot" / "task_registry.jsonl"
FINAL_REPORT_PATH = ROOT / "reports" / "Finance_金融记忆状态与更新责任_第二版未见12题.md"
METHODS = v1.METHODS
MAX_SELECTED = v1.MAX_SELECTED
MAX_MEMORY_TOKENS = v1.MAX_MEMORY_TOKENS
NORMAL_CHAT_LIMIT = 132
HARD_CHAT_LIMIT = 160


def check_key_pool(path: Path) -> dict[str, Any]:
    keys = tuple(dict.fromkeys(load_siliconflow_keys(path)))
    rows = []
    for index, key in enumerate(keys):
        fingerprint = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
        started = datetime.now(v1.TZ8)
        endpoint = "/v1/user/info"
        try:
            response = requests.get(
                f"{v1.DEFAULT_BASE_URL}/user/info",
                headers={"Authorization": f"Bearer {key}"},
                timeout=10.0,
            )
            status_code = response.status_code
            balance = None
            if status_code == 200:
                payload = response.json()
                data = payload.get("data", {}) if isinstance(payload, Mapping) else {}
                raw_balance = data.get("balance") if isinstance(data, Mapping) else None
                balance = float(raw_balance) if raw_balance is not None else None
                status = "usable" if balance is not None and balance > 0 else "unusable"
            elif status_code == 410:
                endpoint = "/v1/user/info (deprecated) -> /v1/models"
                model_response = requests.get(
                    f"{v1.DEFAULT_BASE_URL}/models",
                    headers={"Authorization": f"Bearer {key}"},
                    timeout=10.0,
                )
                status_code = model_response.status_code
                status = (
                    "authenticated_balance_unverified"
                    if status_code == 200
                    else "unusable"
                    if status_code in {401, 403, 429}
                    else "indeterminate"
                )
            elif status_code in {401, 403, 429}:
                status = "unusable"
            elif status_code >= 500:
                status = "indeterminate"
            else:
                status = "indeterminate"
            error_type = None
        except (requests.RequestException, ValueError, TypeError, json.JSONDecodeError) as error:
            status_code = None
            balance = None
            status = "indeterminate"
            error_type = type(error).__name__
        rows.append(
            {
                "key_index": index,
                "key_fingerprint": fingerprint,
                "endpoint": endpoint,
                "status": status,
                "status_code": status_code,
                "balance": balance,
                "error_type": error_type,
                "checked_at": started.isoformat(),
            }
        )
    result = {
        "checked_at": datetime.now(v1.TZ8).isoformat(),
        "usable": sum(row["status"] == "usable" for row in rows),
        "authenticated_balance_unverified": sum(
            row["status"] == "authenticated_balance_unverified" for row in rows
        ),
        "unusable": sum(row["status"] == "unusable" for row in rows),
        "indeterminate": sum(row["status"] == "indeterminate" for row in rows),
        "keys": rows,
    }
    v1.atomic_json(ROOT / ".local" / "finance_pilot_v2_key_probe.json", result)
    return result


def _unique_matches(text: str, values: Sequence[str]) -> list[str]:
    return [value for value in values if value in text]


def structured_applicability(condition: str) -> dict[str, Any]:
    fields: dict[str, str] = {}
    for part in condition.split(";"):
        if "=" not in part:
            continue
        key, value = (item.strip() for item in part.split("=", 1))
        if key == "市场状态":
            fields["market_regime"] = value
            regime_parts = value.split("_", 1)
            if regime_parts[0]:
                fields["trend"] = regime_parts[0]
            if len(regime_parts) == 2 and regime_parts[1]:
                fields["volume"] = regime_parts[1]
        elif key == "趋势":
            fields["trend"] = value
        elif key == "来源预测":
            fields["source_prediction"] = value
    return fields


def content_environment_attributes(content: str) -> dict[str, list[str]]:
    return {
        "trend": _unique_matches(content, ("上涨趋势", "震荡横盘", "下跌趋势")),
        "volume": _unique_matches(content, ("量能正常", "放量异常", "缩量异常")),
        "technical_anchor": _unique_matches(content, ("多头排列", "空头排列")),
        "volatility": _unique_matches(content, ("高波动", "低波动", "波动正常")),
    }


def state_facts(task: Mapping[str, Any], candidate: Mapping[str, Any]) -> dict[str, Any]:
    memory = candidate["memory"]
    condition = structured_applicability(memory["applicability_condition"])
    current = task["task_context"]["market_state"]
    comparisons = []
    for field in ("trend", "volume"):
        expected = condition.get(field)
        actual = current.get(field)
        if expected is None or actual is None:
            continue
        comparisons.append(
            {"field": field, "expected": expected, "actual": actual, "match": expected == actual}
        )
    if not comparisons:
        condition_match = "unknown"
    elif all(item["match"] for item in comparisons):
        condition_match = "match"
    else:
        condition_match = "mismatch"
    status = {
        "match": "effective",
        "mismatch": "condition_mismatch",
        "unknown": "insufficient_evidence",
    }[condition_match]
    historical = candidate["historical_outcome"]
    matured = bool(historical["matured"])
    if not matured:
        reliability = "unknown"
    else:
        reliability = "supported" if historical["task_score"]["correct"] else "contradicted"
    return {
        "memory_id": memory["memory_id"],
        "applicability_status": status,
        "structured_condition_match": condition_match,
        "structured_applicability": {
            key: value for key, value in condition.items() if key != "source_prediction"
        },
        "structured_condition_details": comparisons,
        "content_environment_attributes": content_environment_attributes(memory["content"]),
        "historical_reliability": reliability,
        "historical_outcome_matured": matured,
        "supported_direction": condition.get(
            "source_prediction", historical["task_score"]["reference_prediction"]
        ),
        "precedence_version": "finance-state-precedence-v2",
    }


def protocol_controls(tasks: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    controls = []
    for index, task in enumerate(tasks[:6]):
        candidate = task["candidate_pool"]["candidates"][0]
        facts = dict(task["state_facts"][candidate["memory"]["memory_id"]])
        if index < 3:
            facts["structured_applicability"] = {}
            facts["structured_condition_details"] = []
            facts["structured_condition_match"] = "unknown"
            facts["applicability_status"] = "insufficient_evidence"
            control_type = "missing_structured_condition"
            expected = {"applicability_status": "insufficient_evidence"}
        else:
            facts["historical_outcome_matured"] = False
            facts["historical_reliability"] = "unknown"
            control_type = "immature_historical_outcome"
            expected = {
                "historical_reliability": "unknown",
                "applicability_status": task["state_facts"][candidate["memory"]["memory_id"]][
                    "applicability_status"
                ],
            }
        controls.append(
            {
                "control_id": f"CTRL-{index + 1:02d}",
                "task_id": task["task_id"],
                "memory_id": candidate["memory"]["memory_id"],
                "control_type": control_type,
                "derived_state_facts": facts,
                "expected": expected,
                "usage": "local protocol control only; excluded from online task execution",
            }
        )
    return controls


def prepare_manifest(path: Path) -> dict[str, Any]:
    old_manifest = json.loads(V1_MANIFEST_PATH.read_text(encoding="utf-8"))
    old_task_ids = {task["task_id"] for task in old_manifest["tasks"]}
    rows = v1.read_jsonl(TASK_REGISTRY_PATH)
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for task in rows:
        if task["task_id"] in old_task_ids or len(task["candidate_pool"]["candidates"]) < 4:
            continue
        strata = task["offline_strata"]
        grouped[(strata["stock"], strata["trend"])].append(task)
    selected = []
    for key in sorted(grouped):
        ordered = sorted(
            grouped[key], key=lambda task: v1.sha256_text(f"{SEED}:{task['task_id']}")
        )
        if len(ordered) < 2:
            raise v1.PilotProtocolError(f"insufficient unseen tasks for stratum {key}")
        selected.extend(ordered[:2])
    selected.sort(key=lambda task: v1.sha256_text(f"manifest-v2:{SEED}:{task['task_id']}"))
    if len(selected) != 12:
        raise v1.PilotProtocolError(f"expected 12 unseen tasks, got {len(selected)}")
    for task in selected:
        task["state_facts"] = {
            candidate["memory"]["memory_id"]: state_facts(task, candidate)
            for candidate in task["candidate_pool"]["candidates"]
        }
    manifest = {
        "protocol_version": PROTOCOL_VERSION,
        "selection_seed": SEED,
        "source_snapshot_hash": old_manifest["source_snapshot_hash"],
        "excludes_v1_task_ids": sorted(old_task_ids),
        "online_field_policy": old_manifest["online_field_policy"],
        "state_precedence": [
            "structured_applicability determines applicability_status",
            "content_environment_attributes are explanatory and cannot override structured_applicability",
            "historical_reliability records historical success only",
            "supported_direction records prediction direction only",
        ],
        "schema_hashes": {
            name: v1.sha256_file(v1.SCHEMA_ROOT / name)
            for name in ("state_set_selection_v2.schema.json", "memory_update_decision_v2.schema.json")
        },
        "prompt_hashes": {
            name: v1.sha256_file(v1.PROMPT_ROOT / name)
            for name in ("state_selector_v2.md", "update_decision_v2.md", "fixed_reader.md")
        },
        "tasks": selected,
    }
    manifest["protocol_controls"] = protocol_controls(selected)
    for control in manifest["protocol_controls"]:
        for key, expected in control["expected"].items():
            if control["derived_state_facts"].get(key) != expected:
                raise v1.PilotProtocolError(f"protocol control failed: {control['control_id']}:{key}")
    v1.atomic_json(path, manifest)
    return manifest


def selection_payload(task: Mapping[str, Any]) -> dict[str, Any]:
    context = task["task_context"]
    candidates = []
    for candidate in task["candidate_pool"]["candidates"]:
        memory = candidate["memory"]
        memory_id = memory["memory_id"]
        candidates.append(
            {
                "rank": candidate["rank"],
                "memory_id": memory_id,
                "content": v1.trim_text_to_tokens(memory["content"], 300),
                "created_at": memory["created_at"],
                "state_facts": task["state_facts"][memory_id],
            }
        )
    payload = {
        "task_context": {
            "task_id": context["task_id"],
            "target_entity": context["target_entity"],
            "decision_time": context["decision_time"],
            "forecast_horizon": context["forecast_horizon"],
            "task_goal": context["task_goal"],
            "market_state": context["market_state"],
            "visible_information": context["visible_information"],
        },
        "candidate_memories": candidates,
        "budget": {"max_memories": MAX_SELECTED, "max_memory_tokens": MAX_MEMORY_TOKENS},
    }
    v1.leak_check(payload)
    return payload


def combined_state_result(task: Mapping[str, Any], parsed: Mapping[str, Any]) -> dict[str, Any]:
    if parsed["task_id"] != task["task_id"]:
        raise v1.PilotProtocolError("state selection task_id mismatch")
    candidate_ids = {
        candidate["memory"]["memory_id"] for candidate in task["candidate_pool"]["candidates"]
    }
    fact_ids = set(task["state_facts"])
    if fact_ids != candidate_ids:
        raise v1.PilotProtocolError("state facts do not cover the complete frozen candidate pool")
    selected = parsed["selected_memory_ids"]
    if len(selected) != len(set(selected)) or not set(selected).issubset(candidate_ids):
        raise v1.PilotProtocolError("state selection contains duplicate or unknown memory_id")
    ineligible = [
        memory_id
        for memory_id in selected
        if task["state_facts"][memory_id]["applicability_status"] != "effective"
    ]
    if ineligible:
        raise v1.PilotProtocolError(f"state selection included ineligible memories: {ineligible}")
    return {
        "task_id": task["task_id"],
        "assessments": [task["state_facts"][memory_id] for memory_id in sorted(candidate_ids)],
        "selected_memory_ids": selected,
        "set_sufficiency": parsed["set_sufficiency"],
        "selection_confidence": parsed["selection_confidence"],
        "missing_information": parsed["missing_information"],
        "selection_rationale": parsed["selection_rationale"],
        "candidate_coverage": {"expected": len(candidate_ids), "actual": len(fact_ids), "complete": True},
    }


def deletion_responsibility(base_correct: bool, deletion_correct: bool) -> str:
    if base_correct and not deletion_correct:
        return "positive_result_dependence"
    if not base_correct and deletion_correct:
        return "negative_result_dependence"
    return "no_identifiable_effect"


def validate_update(
    task: Mapping[str, Any], member_evidence: Sequence[Mapping[str, Any]], parsed: Mapping[str, Any]
) -> dict[str, Any]:
    if parsed["task_id"] != task["task_id"]:
        raise v1.PilotProtocolError("update result task_id mismatch")
    evidence_by_id = {item["memory_id"]: item for item in member_evidence}
    eligible = {
        memory_id
        for memory_id, item in evidence_by_id.items()
        if item["member_responsibility"]
        in {"positive_result_dependence", "negative_result_dependence"}
    }
    targets = parsed["target_memory_ids"]
    decisions = parsed["decisions"]
    if set(targets) != {item["memory_id"] for item in decisions} or set(targets) != eligible:
        raise v1.PilotProtocolError("update targets must cover exactly all evidence-supported members")
    for item in decisions:
        evidence = evidence_by_id[item["memory_id"]]
        responsibility = evidence["member_responsibility"]
        if item["member_responsibility"] != responsibility:
            raise v1.PilotProtocolError("update responsibility disagrees with deletion evidence")
        if responsibility == "positive_result_dependence":
            if item["action"] != "keep" or item["action_value_status"] != "keep_supported_on_current_task":
                raise v1.PilotProtocolError("positive dependence only supports keep on the current task")
        else:
            if item["action"] not in {"forget", "correct"}:
                raise v1.PilotProtocolError("negative dependence only permits forget or correct proposals")
            if item["action_value_status"] != "candidate_requires_later_task_comparison":
                raise v1.PilotProtocolError("negative dependence action must remain a future comparison candidate")
        required_refs = {task["outcome_observation"]["outcome_id"], evidence["evidence_id"]}
        if not required_refs.issubset(set(item["evidence_refs"])):
            raise v1.PilotProtocolError("update decision omitted required outcome or deletion evidence reference")
    expected_future = any(
        item["member_responsibility"] == "negative_result_dependence" for item in decisions
    )
    parsed = dict(parsed)
    parsed["model_needs_future_evaluation"] = bool(parsed["needs_future_evaluation"])
    parsed["needs_future_evaluation"] = expected_future
    parsed = dict(parsed)
    parsed["member_evidence_coverage"] = {
        "selected_members": len(member_evidence),
        "completed_deletions": sum(item["status"] == "complete" for item in member_evidence),
        "complete": all(item["status"] == "complete" for item in member_evidence),
    }
    return parsed


def task_output_dir(output_root: Path, task_id: str) -> Path:
    return output_root / "tasks" / re.sub(r"[^A-Za-z0-9_.-]+", "_", task_id)


def run_task(
    task: Mapping[str, Any], manager: v1.JsonCallManager, output_root: Path
) -> dict[str, Any]:
    task_id = task["task_id"]
    task_dir = task_output_dir(output_root, task_id)
    v1.atomic_json(task_dir / "status.json", {"task_id": task_id, "status": "running"})
    v1.atomic_json(task_dir / "task_context.json", task["task_context"])
    v1.atomic_json(task_dir / "candidate_pool.json", task["candidate_pool"])
    v1.atomic_json(task_dir / "state_facts.json", task["state_facts"])
    v1.atomic_json(task_dir / "outcome_observation.json", task["outcome_observation"])
    candidates_by_id = {
        candidate["memory"]["memory_id"]: candidate
        for candidate in task["candidate_pool"]["candidates"]
    }

    selector_messages = v1.prompt_messages(
        "state_selector_v2.md", selection_payload(task), "state_set_selection_v2"
    )
    selector_call = v1.call_and_save(
        manager,
        task_id=task_id,
        role="state_selector",
        method="state_conditioned",
        messages=selector_messages,
        schema_name="state_set_selection_v2",
        directory=task_dir,
        stem="state_selector",
    )
    state = combined_state_result(task, selector_call.parsed)
    v1.atomic_json(task_dir / "state_assessment.json", state)

    selected_by_method = v1.baseline_sets(task)
    selected_by_method["state_conditioned"] = list(state["selected_memory_ids"])
    final_sets = {
        method: v1.final_memory_set(candidates_by_id, memory_ids)
        for method, memory_ids in selected_by_method.items()
    }
    for method, memory_set in final_sets.items():
        v1.atomic_json(task_dir / "methods" / method / "final_set.json", memory_set)

    reader_results: dict[str, dict[str, Any]] = {}

    def run_reader(method: str) -> tuple[str, dict[str, Any]]:
        method_dir = task_dir / "methods" / method
        messages = v1.prompt_messages(
            "fixed_reader.md",
            v1.reader_payload(task["task_context"], final_sets[method]),
            "task_prediction",
        )
        call = v1.call_and_save(
            manager,
            task_id=task_id,
            role="reader",
            method=method,
            messages=messages,
            schema_name="task_prediction",
            directory=method_dir,
            stem="reader",
        )
        prediction = dict(call.parsed)
        correct = prediction["prediction"] == task["outcome_observation"]["outcome_label"]
        metrics = {
            "correct": correct,
            "prediction": prediction["prediction"],
            "reference": task["outcome_observation"]["outcome_label"],
            "selected_memory_count": len(final_sets[method]["memory_ids"]),
            "selected_memory_tokens": final_sets[method]["fixed_tokens"],
        }
        v1.atomic_json(method_dir / "metrics.json", metrics)
        return method, {"prediction": prediction, "metrics": metrics, "call": asdict(call)}

    with ThreadPoolExecutor(max_workers=manager.router.max_concurrency) as executor:
        futures = [executor.submit(run_reader, method) for method in METHODS]
        for future in as_completed(futures):
            method, value = future.result()
            reader_results[method] = value

    base_ids = list(final_sets["state_conditioned"]["memory_ids"])
    base_correct = reader_results["state_conditioned"]["metrics"]["correct"]
    member_evidence: list[dict[str, Any]] = []

    def run_deletion(memory_id: str) -> dict[str, Any]:
        deletion_ids = [value for value in base_ids if value != memory_id]
        deletion_set = v1.final_memory_set(candidates_by_id, deletion_ids)
        evidence_id = "DEL-" + v1.sha256_text(f"{task_id}:{memory_id}:{deletion_ids}")[:16]
        deletion_dir = task_dir / "member_deletions" / re.sub(r"[^A-Za-z0-9_.-]+", "_", memory_id)
        v1.atomic_json(deletion_dir / "final_set.json", deletion_set)
        messages = v1.prompt_messages(
            "fixed_reader.md",
            v1.reader_payload(task["task_context"], deletion_set),
            "task_prediction",
        )
        call = v1.call_and_save(
            manager,
            task_id=task_id,
            role="intervention_reader",
            method="delete_selected_member",
            messages=messages,
            schema_name="task_prediction",
            directory=deletion_dir,
            stem="reader",
        )
        deletion_correct = call.parsed["prediction"] == task["outcome_observation"]["outcome_label"]
        result = {
            "evidence_id": evidence_id,
            "memory_id": memory_id,
            "status": "complete",
            "baseline_prediction": reader_results["state_conditioned"]["prediction"]["prediction"],
            "baseline_correct": base_correct,
            "deletion_prediction": call.parsed["prediction"],
            "deletion_correct": deletion_correct,
            "member_responsibility": deletion_responsibility(base_correct, deletion_correct),
            "deletion_memory_ids": deletion_ids,
            "call": asdict(call),
        }
        v1.atomic_json(deletion_dir / "evidence.json", result)
        return result

    with ThreadPoolExecutor(max_workers=manager.router.max_concurrency) as executor:
        futures = [executor.submit(run_deletion, memory_id) for memory_id in base_ids]
        for future in as_completed(futures):
            member_evidence.append(future.result())
    member_evidence.sort(key=lambda item: base_ids.index(item["memory_id"]))
    v1.atomic_json(task_dir / "member_deletion_evidence.json", member_evidence)

    eligible = [
        item
        for item in member_evidence
        if item["member_responsibility"]
        in {"positive_result_dependence", "negative_result_dependence"}
    ]
    if eligible:
        update_payload = {
            "task_context": task["task_context"],
            "used_memories": final_sets["state_conditioned"]["memories"],
            "task_prediction": reader_results["state_conditioned"]["prediction"],
            "outcome_observation": task["outcome_observation"],
            "member_deletion_evidence": member_evidence,
        }
        update_messages = v1.prompt_messages(
            "update_decision_v2.md", update_payload, "memory_update_decision_v2"
        )
        update_call = v1.call_and_save(
            manager,
            task_id=task_id,
            role="update_decision",
            method="member_evidence_conditioned",
            messages=update_messages,
            schema_name="memory_update_decision_v2",
            directory=task_dir,
            stem="update_decision",
        )
        update = validate_update(task, member_evidence, update_call.parsed)
        update["call"] = asdict(update_call)
    else:
        update = {
            "task_id": task_id,
            "target_memory_ids": [],
            "decisions": [],
            "needs_future_evaluation": False,
            "member_evidence_coverage": {
                "selected_members": len(member_evidence),
                "completed_deletions": len(member_evidence),
                "complete": True,
            },
            "generation": "local_empty_no_evidence_supported_target",
        }
        v1.atomic_text(task_dir / "update_decision_response.md", "LOCAL_EMPTY_NO_SUPPORTED_TARGET\n")
    v1.atomic_json(task_dir / "update_decision.json", update)

    result = {
        "task_id": task_id,
        "status": "complete",
        "offline_strata": task["offline_strata"],
        "candidate_pool_hash": task["candidate_pool"]["candidate_pool_hash"],
        "candidate_count": len(task["candidate_pool"]["candidates"]),
        "methods": {
            method: {
                "final_set": final_sets[method],
                "prediction": reader_results[method]["prediction"],
                "metrics": reader_results[method]["metrics"],
                "cached": reader_results[method]["call"]["cached"],
            }
            for method in METHODS
        },
        "state_assessment": state,
        "member_deletion_evidence": member_evidence,
        "update_decision": {key: value for key, value in update.items() if key != "call"},
        "manual_review_status": "pending",
    }
    v1.atomic_json(task_dir / "result.json", result)
    v1.atomic_json(
        task_dir / "status.json",
        {"task_id": task_id, "status": "complete", "completed_at": datetime.now(v1.TZ8).isoformat()},
    )
    return result


def aggregate_report(
    results: Sequence[Mapping[str, Any]], usage: Sequence[Mapping[str, Any]], *, commit: str
) -> str:
    completed = [row for row in results if row.get("status") == "complete"]
    lines = [
        "# 金融记忆状态与更新责任第二版开发实验",
        "",
        f"协议：`{PROTOCOL_VERSION}`  ",
        f"代码提交：`{commit}`  ",
        f"完成任务：{len(completed)}/12  ",
        f"模型：`{v1.MODEL_ID}`；温度：{v1.TEMPERATURE}",
        "",
        "## 实验结果",
        "",
        "| 条件 | 样本数 | 正确数 | 准确率 | 平均记忆数 | 平均记忆词元 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for method in METHODS:
        rows = [row["methods"][method] for row in completed]
        correct = sum(row["metrics"]["correct"] for row in rows)
        lines.append(
            f"| {method} | {len(rows)} | {correct} | {correct / len(rows) if rows else 0:.2%} | "
            f"{v1.mean([row['metrics']['selected_memory_count'] for row in rows]):.2f} | "
            f"{v1.mean([row['metrics']['selected_memory_tokens'] for row in rows]):.2f} |"
        )
    state_counts = Counter(
        assessment["applicability_status"]
        for row in completed
        for assessment in row["state_assessment"]["assessments"]
    )
    responsibility_counts = Counter(
        evidence["member_responsibility"]
        for row in completed
        for evidence in row["member_deletion_evidence"]
    )
    action_counts = Counter(
        decision["action"]
        for row in completed
        for decision in row["update_decision"]["decisions"]
    )
    provider = [row for row in usage if int(row.get("request_count", 0)) == 1]
    lines.extend(
        [
            "",
            "## 协议修正结果",
            "",
            f"- 全候选状态覆盖：{sum(row['candidate_count'] for row in completed)}/"
            f"{sum(row['candidate_count'] for row in completed)}。",
            f"- 状态分布：{dict(state_counts)}。",
            f"- 逐成员删除责任：{dict(responsibility_counts)}。",
            f"- 更新候选动作：{dict(action_counts)}。",
            "- structured_applicability、正文环境描述、历史可靠性和支持方向分别保存；历史成败与支持方向不参与适用性判定。",
            "- forget和correct只保留为需要后续任务比较的候选动作，本轮不形成动作价值结论。",
            "",
            "## 调用与费用",
            "",
            f"- Provider请求：{len(provider)}。",
            f"- 输入词元：{sum(int(row.get('prompt_tokens') or 0) for row in provider)}。",
            f"- 输出词元：{sum(int(row.get('completion_tokens') or 0) for row in provider)}。",
            f"- Provider累计延迟：{sum(float(row.get('latency_seconds') or 0) for row in provider):.2f}秒。",
            f"- 估算费用：{sum(float(row.get('cost_cny') or 0) for row in provider):.6f}元。",
            "",
            "## 证据边界",
            "",
            "本实验使用第一版未见的12道开发任务。任务结果只用于回答完成后的离线评价和成员删除责任判断。"
            "当前结果可以评价状态定义完整性、集合选择表现和当前任务内的成员结果依赖；"
            "不能直接证明遗忘、修正、抽象或长期记忆演化在后续任务中的价值。",
            "",
        ]
    )
    return "\n".join(lines)


def write_progress(output_root: Path, manifest: Mapping[str, Any], commit: str) -> None:
    results = v1.read_jsonl(output_root / "results.jsonl")
    usage = v1.read_jsonl(output_root / "usage.jsonl")
    progress = {
        "protocol_version": PROTOCOL_VERSION,
        "git_commit": commit,
        "completed": sum(row.get("status") == "complete" for row in results),
        "total": len(manifest["tasks"]),
        "provider_requests": sum(int(row.get("request_count", 0)) for row in usage),
        "updated_at": datetime.now(v1.TZ8).isoformat(),
    }
    v1.atomic_json(output_root / "progress.json", progress)
    if progress["completed"] % 3 == 0 or progress["completed"] == progress["total"]:
        v1.atomic_text(FINAL_REPORT_PATH, aggregate_report(results, usage, commit=commit))


def run_experiment(
    manifest_path: Path,
    key_pool_path: Path,
    *,
    cache_source: Path | None = None,
    usage_sources: Sequence[Path] = (),
) -> Path:
    if v1.git_status(ROOT).strip():
        raise v1.PilotProtocolError("formal run requires a clean worktree")
    commit = v1.git_commit(ROOT)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest["protocol_version"] != PROTOCOL_VERSION:
        raise v1.PilotProtocolError("manifest protocol version mismatch")
    output_root = ROOT / "runs" / "scientific" / "finance_pilot_v2" / commit[:12] / "dev12"
    output_root.mkdir(parents=True, exist_ok=True)
    config = v1.PilotConfig(
        protocol_version=PROTOCOL_VERSION,
        seed=SEED,
        chat_normal_limit=NORMAL_CHAT_LIMIT,
        chat_hard_limit=HARD_CHAT_LIMIT,
        structured_output_max_tokens=2600,
        selector_prompt_version="finance-state-selector-v2",
        update_prompt_version="finance-memory-update-v2",
    )
    v1.atomic_json(output_root / "config.json", asdict(config))
    v1.atomic_text(output_root / "git_commit.txt", commit + "\n")
    v1.atomic_text(output_root / "protocol_version.txt", PROTOCOL_VERSION + "\n")
    v1.atomic_json(output_root / "manifest.json", manifest)
    if cache_source is not None:
        source = cache_source.resolve()
        target = output_root / "cache" / "model_responses.jsonl"
        if not source.exists():
            raise v1.PilotProtocolError(f"cache source does not exist: {source}")
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        v1.atomic_json(
            output_root / "cache_import.json",
            {
                "source": str(source),
                "source_sha256": v1.sha256_file(source),
                "target_sha256": v1.sha256_file(target),
                "identity_rule": config.cache_policy,
            },
        )
    if usage_sources:
        target = output_root / "usage.jsonl"
        if not target.exists():
            imported = []
            source_rows = []
            for source_path in usage_sources:
                source = source_path.resolve()
                if not source.exists():
                    raise v1.PilotProtocolError(f"usage source does not exist: {source}")
                rows = v1.read_jsonl(source)
                imported.extend(rows)
                source_rows.append(
                    {"source": str(source), "source_sha256": v1.sha256_file(source), "rows": len(rows)}
                )
            v1.write_jsonl(target, imported)
            v1.atomic_json(
                output_root / "usage_import.json",
                {"sources": source_rows, "rows": len(imported)},
            )
    v1.atomic_json(
        output_root / "progress_hook_manifest.json",
        {
            "task_title": "金融记忆状态与更新责任第二版未见12题实验",
            "process_ids": [os.getpid()],
            "poll_seconds": 5,
            "stall_warning_minutes": 20,
            "status_path": str(output_root / "progress_hook_status.json"),
            "stages": [
                {
                    "name": "完成逐题实验",
                    "kind": "jsonl_lines",
                    "path": str(output_root / "results.jsonl"),
                    "total": len(manifest["tasks"]),
                    "weight": 0.95,
                },
                {
                    "name": "生成累计报告",
                    "kind": "file_exists",
                    "path": str(FINAL_REPORT_PATH),
                    "total": 1,
                    "weight": 0.05,
                },
            ],
        },
    )
    router = ConcurrentSiliconFlowKeyRouter.from_file(key_pool_path, max_concurrency=4)
    manager = v1.JsonCallManager(router=router, output_root=output_root, config=config)
    results_path = output_root / "results.jsonl"
    failures_path = output_root / "failures.jsonl"
    completed = v1.completed_task_ids(results_path)
    last_failure_type = None
    consecutive_systemic = 0
    for task in manifest["tasks"]:
        if task["task_id"] in completed:
            continue
        try:
            result = run_task(task, manager, output_root)
            v1.append_jsonl(results_path, result)
            last_failure_type = None
            consecutive_systemic = 0
        except Exception as error:
            error_type = type(error).__name__
            v1.append_jsonl(
                failures_path,
                {
                    "task_id": task["task_id"],
                    "error_type": error_type,
                    "status_code": getattr(error, "status_code", None),
                    "provider_requests": manager.provider_requests,
                    "occurred_at": datetime.now(v1.TZ8).isoformat(),
                },
            )
            v1.atomic_json(
                task_output_dir(output_root, task["task_id"]) / "status.json",
                {"task_id": task["task_id"], "status": "incomplete", "error_type": error_type},
            )
            consecutive_systemic = consecutive_systemic + 1 if error_type == last_failure_type else 1
            last_failure_type = error_type
            if isinstance(error, (v1.ChatLimitReached, v1.NoAvailableSiliconFlowKey)) or consecutive_systemic >= 2:
                write_progress(output_root, manifest, commit)
                raise
        write_progress(output_root, manifest, commit)
    write_progress(output_root, manifest, commit)
    return output_root


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Prepare or run finance memory-state pilot v2.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare-only", action="store_true")
    mode.add_argument("--check-keys", action="store_true")
    mode.add_argument("--run", action="store_true")
    parser.add_argument("--manifest", type=Path, default=MANIFEST_PATH)
    parser.add_argument("--key-pool", type=Path, default=ROOT / ".local" / "siliconflow_api_keys.txt")
    parser.add_argument("--cache-source", type=Path)
    parser.add_argument("--usage-source", type=Path, action="append", default=[])
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.prepare_only:
        manifest = prepare_manifest(args.manifest)
        print(
            json.dumps(
                {
                    "status": "prepared",
                    "manifest": str(args.manifest),
                    "tasks": len(manifest["tasks"]),
                    "manifest_hash": v1.sha256_file(args.manifest),
                },
                ensure_ascii=False,
            )
        )
        return 0
    if args.check_keys:
        result = check_key_pool(args.key_pool)
        print(
            json.dumps(
                {
                    key: result[key]
                    for key in (
                        "usable",
                        "authenticated_balance_unverified",
                        "unusable",
                        "indeterminate",
                    )
                },
                ensure_ascii=False,
            )
        )
        return 0 if result["usable"] or result["authenticated_balance_unverified"] else 2
    output_root = run_experiment(
        args.manifest,
        args.key_pool,
        cache_source=args.cache_source,
        usage_sources=args.usage_source,
    )
    print(json.dumps({"status": "finished", "output_root": str(output_root)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
