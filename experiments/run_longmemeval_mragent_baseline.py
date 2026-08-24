from __future__ import annotations

import argparse
import copy
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from time import perf_counter
from typing import Any, Mapping, Sequence

from adapters.memory.mragent_backend import MRAgentMemoryBackend
from agent.agent import Agent
from common import config
from data.embed_rewrite import embed_sample
from experience_control.reporting.task_artifacts import atomic_json
from experiments.longmemeval_formal_preprocess import _validate_cache
from experiments.run_longmemeval_nested import _configure_siliconflow
from experiments.scientific_common import (
    EMBEDDING_MODEL_ID,
    MODEL_ID,
    ROOT,
    TEMPERATURE,
    append_jsonl,
    assert_online_only,
    canonical_hash,
    git_commit,
    jsonl_rows,
    load_manifest,
    scientific_input_root,
)
from llm.controller import LLM
from memory.controller import MemoryController
from memory.system import MemorySystem
from run import get_conv_embeddings


PROTOCOL = "longmemeval-independent-mragent-v1"
TURN_POLICIES = ("upstream_user_only", "full")


class _SiliconFlowLLM(LLM):
    """Bind upstream calls whose default model was captured at import time."""

    def chat_text(self, **kwargs):
        kwargs.setdefault("model", MODEL_ID)
        return super().chat_text(**kwargs)

    def chat_markdown(self, messages, **kwargs):
        kwargs.setdefault("model", MODEL_ID)
        return super().chat_markdown(messages, **kwargs)

    def chat_with_tools_once(self, **kwargs):
        kwargs.setdefault("model", MODEL_ID)
        return super().chat_with_tools_once(**kwargs)


def _ensure_inputs(split: str, manifest: Mapping[str, Any]) -> Path:
    root = scientific_input_root(manifest, split)
    required = (root / "online.json", root / "evaluation.json", root / "metadata.json")
    if not all(path.is_file() for path in required):
        subprocess.run(
            [
                str(ROOT / ".venv" / "Scripts" / "python.exe"),
                "-m",
                "experiments.prepare_longmemeval_scientific_inputs",
                "--split",
                split,
            ],
            cwd=ROOT,
            check=True,
        )
    return root


def _visible_task(value: Mapping[str, Any], turn_policy: str) -> dict[str, Any]:
    visible = dict(value)
    visible["sessions"] = [
        {
            **session,
            "turns": [
                turn
                for turn in session["turns"]
                if turn_policy == "full" or turn["role"] == "user"
            ],
        }
        for session in value["sessions"]
    ]
    assert_online_only(visible)
    return visible


def _session_sample(task: Mapping[str, Any]) -> dict[str, str]:
    return {
        f"session_{session['session_index']}": "\n".join(
            [f"time:{session.get('date') or ''}"]
            + [
                f"dia_id:{turn['turn_id']} {turn['role']}:{turn['content']}"
                for turn in session["turns"]
            ]
        )
        for session in task["sessions"]
    }


def _raw_text(task: Mapping[str, Any]) -> dict[str, dict[str, str]]:
    return {
        f"D{session['session_index']}": {
            turn["turn_id"]: f"{turn['role']}:{turn['content']}"
            for turn in session["turns"]
        }
        for session in task["sessions"]
    }


def _support_bundles(
    backend: MRAgentMemoryBackend, support: Sequence[str]
) -> tuple[Any, ...]:
    support_turns = {
        turn_id
        for value in support
        for turn_id in re.findall(r"D\d+:\d+", str(value))
    }
    bundles = []
    seen = set()
    for event_id, event in backend.memory.episode_events.items():
        if not support_turns.intersection(backend._origin_ids(event.origin)):
            continue
        bundle = backend.build_bundle(event_id)
        if bundle.memory_id not in seen:
            bundles.append(bundle)
            seen.add(bundle.memory_id)
    return tuple(bundles)


def _configure_runtime(turn_policy: str) -> None:
    _configure_siliconflow()
    key = os.environ["OPENAI_COMPATIBLE_API_KEY"]
    from llm import embeddings

    os.environ["OPENAI_API_KEY"] = key
    embeddings.EMBED_API_KEY = key
    embeddings.EMBED_BASE_URL = "https://api.siliconflow.cn/v1"
    embeddings.EMBED_MODEL = EMBEDDING_MODEL_ID
    config.OPENROUTER_URL = "https://api.siliconflow.cn/v1"
    config.API_KEY = key
    config.dataset = config.DATASET = "LM"
    config.LM_TURN_POLICY = turn_policy
    config.LM_REWRITE_BATCH = 1
    config.MODEL = config.CHOOSE_MODEL = config.RE_MODEL = MODEL_ID
    config.MODEL_NAME = "deepseekv4flash"
    config.MODEL_TEMPERATURE = TEMPERATURE
    # common.config is imported before _configure_siliconflow mutates the
    # environment, so apply the fixed provider mode to the live module too.
    config.LLM_DISABLE_THINKING = True


def _consecutive_api_failures(path: Path) -> int:
    count = 0
    for row in reversed(jsonl_rows(path)):
        if row.get("status") != "failed":
            break
        count += 1
    return count


def _baseline_config(
    *,
    manifest: Mapping[str, Any],
    commit: str,
    split: str,
    turn_policy: str,
) -> dict[str, Any]:
    value = {
        "protocol": PROTOCOL,
        "git_commit": commit,
        "manifest_hash": canonical_hash(manifest),
        "split": split,
        "turn_policy": turn_policy,
        "model_id": MODEL_ID,
        "temperature": TEMPERATURE,
        "disable_thinking": True,
        "lm_rewrite_batch": 1,
        "question_type_visible_online": False,
    }
    value["config_hash"] = canonical_hash(value)
    return value


def _completed_cache_is_equivalent(
    task_root: Path,
    sample: Mapping[str, str] | None = None,
) -> bool:
    rewrite_path = task_root / "rewrite.jsonl"
    if not rewrite_path.is_file():
        return False
    rows = jsonl_rows(rewrite_path)
    source_texts = tuple(sample.values()) if sample is not None else (None,) * len(rows)
    if len(rows) != len(source_texts):
        return False
    for row, source_text in zip(rows, source_texts, strict=True):
        events = next(iter(row.values())) if row else None
        if not isinstance(events, dict):
            return False
        topics = events.get("topics") or {}
        if not isinstance(topics, dict) or any(
            not isinstance(text, str) for text in topics.values()
        ):
            return False
        if source_text is not None and not re.search(
            r"dia_id\s*:", source_text, re.IGNORECASE
        ):
            if any(
                events.get(field)
                for field in ("sentence", "topics", "personal_sentences")
            ):
                return False
            continue
        for sentence in events.get("sentence") or ():
            if not isinstance(sentence, dict):
                return False
            if not re.fullmatch(r"D\d+:\d+", str(sentence.get("origin", ""))):
                return False
            if not re.fullmatch(r"D\d+:\d+-\d+", str(sentence.get("id", ""))):
                return False
    return True


def _copy_task_cache(source: Path, target: Path) -> None:
    if not source.is_dir():
        return
    for source_path in source.rglob("*"):
        if not source_path.is_file():
            continue
        relative = source_path.relative_to(source)
        target_path = target / relative
        target_path.parent.mkdir(parents=True, exist_ok=True)
        if target_path.exists():
            if target_path.read_bytes() != source_path.read_bytes():
                raise ValueError(f"target task cache differs: {target_path}")
            continue
        shutil.copy2(source_path, target_path)


def replay_completed(
    split: str,
    turn_policy: str,
    *,
    source_commit: str,
) -> int:
    if turn_policy not in TURN_POLICIES:
        raise ValueError(f"unsupported MRAgent turn policy: {turn_policy}")
    manifest, _, output_name = load_manifest(split)
    commit = git_commit(require_clean=True)
    if source_commit == commit:
        raise ValueError("source and target commits must differ")
    source_root = (
        ROOT
        / "runs"
        / "scientific"
        / "mragent_baseline"
        / source_commit
        / output_name
        / turn_policy
    )
    target_root = (
        ROOT
        / "runs"
        / "scientific"
        / "mragent_baseline"
        / commit
        / output_name
        / turn_policy
    )
    source_config = json.loads(
        (source_root / "config.json").read_text(encoding="utf-8")
    )
    expected_source = _baseline_config(
        manifest=manifest,
        commit=source_commit,
        split=split,
        turn_policy=turn_policy,
    )
    if source_config != expected_source:
        raise ValueError("source baseline configuration is not equivalent")
    target_config = _baseline_config(
        manifest=manifest,
        commit=commit,
        split=split,
        turn_policy=turn_policy,
    )
    atomic_json(target_root / "config.json", target_config)
    target_results = target_root / "results.jsonl"
    existing = {row["task_id"]: row for row in jsonl_rows(target_results)}
    input_root = scientific_input_root(manifest, split)
    online_values = json.loads((input_root / "online.json").read_text(encoding="utf-8"))
    online_by_id = {str(task["task_id"]): task for task in online_values}
    replayed = 0
    requires_rerun = set()
    source_rows = jsonl_rows(source_root / "results.jsonl")
    for source_row in source_rows:
        task_id = str(source_row["task_id"])
        if task_id in existing:
            registration = existing[task_id].get("registration", {})
            if registration.get("equivalence_verified") is not True:
                raise ValueError(f"target contains an unverified result: {task_id}")
            continue
        sample = _session_sample(_visible_task(online_by_id[task_id], turn_policy))
        if not _completed_cache_is_equivalent(
            source_root / "tasks" / task_id,
            sample,
        ):
            requires_rerun.add(task_id)
            continue
        value = copy.deepcopy(source_row)
        value.update(
            {
                "git_commit": commit,
                "config_hash": target_config["config_hash"],
                "api_usage": [],
                "source_api_usage": list(source_row.get("api_usage", ())),
                "registration": {
                    "mode": "cache_replay",
                    "equivalence_verified": True,
                    "source_git_commit": source_commit,
                    "source_config_hash": source_row["config_hash"],
                    "checks": {
                        "configuration": True,
                        "rewrite_ids": True,
                        "topic_text_shapes": True,
                    },
                },
            }
        )
        append_jsonl(target_results, value)
        existing[task_id] = value
        replayed += 1

    completed_ids = set(existing)
    manifest_ids = set(manifest["ids"])
    for task_id in sorted(manifest_ids.difference(completed_ids)):
        if task_id in requires_rerun:
            continue
        _copy_task_cache(
            source_root / "tasks" / task_id,
            target_root / "tasks" / task_id,
        )
    atomic_json(
        target_root / "equivalence_summary.json",
        {
            "source_git_commit": source_commit,
            "target_git_commit": commit,
            "turn_policy": turn_policy,
            "registered": len(existing),
            "newly_registered": replayed,
            "requires_rerun": len(manifest_ids.difference(completed_ids)),
            "non_equivalent_completed_tasks": sorted(requires_rerun),
        },
    )
    return replayed


def _task_result(
    task: Mapping[str, Any],
    *,
    task_root: Path,
    usage_path: Path,
    turn_policy: str,
) -> dict[str, Any]:
    usage_before = len(jsonl_rows(usage_path))
    sample = _session_sample(task)
    rewrite_path = task_root / "rewrite.jsonl"
    keyword_path = task_root / "keyword.jsonl"
    embedding_path = task_root / "embedding.pkl"
    task_root.mkdir(parents=True, exist_ok=True)
    expected = len(sample)
    llm = _SiliconFlowLLM(
        usage_log_path=str(usage_path),
        usage_role="mragent_rewrite",
        usage_task_id=str(task["task_id"]),
    )
    memory = MemorySystem()
    agent = Agent(llm, memory, MemoryController(memory, llm))

    done = len(jsonl_rows(rewrite_path))
    if done > expected:
        raise ValueError("MRAgent rewrite cache exceeds the frozen session count")
    if done < expected:
        llm.set_usage_context(role="mragent_rewrite", task_id=str(task["task_id"]))
        agent.rewrite_sample(sample, str(rewrite_path), session_id_ref=done + 1)
    _validate_cache(rewrite_path, expected, "rewrite")

    done = len(jsonl_rows(keyword_path))
    if done > expected:
        raise ValueError("MRAgent keyword cache exceeds the frozen session count")
    if done < expected:
        llm.set_usage_context(role="mragent_keyword", task_id=str(task["task_id"]))
        agent.extract_keyword_sample(str(keyword_path), str(rewrite_path), done)
    _validate_cache(keyword_path, expected, "keyword")

    os.environ["P3_EMBEDDING_USAGE_LOG_PATH"] = str(usage_path)
    os.environ["P3_EMBEDDING_TASK_ID"] = str(task["task_id"])
    if not embedding_path.is_file():
        embed_sample(
            [{"question": task["question"]}],
            str(rewrite_path),
            str(embedding_path),
        )
    embeddings, question_embeddings, topic_ids, topic_embeddings = get_conv_embeddings(
        str(embedding_path)
    )
    if len(question_embeddings) != 1:
        raise ValueError("MRAgent baseline requires one question embedding per task")
    agent.store_raw_text(
        _raw_text(task), embeddings, topic_ids, topic_embeddings
    )
    agent.store_keyword(str(keyword_path), str(rewrite_path))
    llm.set_usage_context(role="mragent_answer", task_id=str(task["task_id"]))
    anchor = task.get("temporal_anchor")
    current_date = str(anchor).split(" ", 1)[0].replace("/", "-") if anchor else None
    answer, support = agent.answer_question(
        str(task["question"]),
        category=None,
        question_emb=question_embeddings[0],
        lm_current_date=current_date,
    )
    backend = MRAgentMemoryBackend(memory)
    bundles = _support_bundles(backend, tuple(support or ()))
    usage_after = jsonl_rows(usage_path)
    return {
        "task_id": task["task_id"],
        "turn_policy": turn_policy,
        "reader": {
            "answer": str(answer),
            "raw_response": str(answer),
            "used_memory_ids": [bundle.memory_id for bundle in bundles],
            "rationale": "Independent original MRAgent execution.",
            "cached": False,
        },
        "bundles": [bundle.to_dict() for bundle in bundles],
        "support_origins": list(support or ()),
        "api_usage": list(usage_after[usage_before:]),
    }


def run(
    split: str,
    turn_policy: str,
    *,
    allow_main_test: bool = False,
    limit: int | None = None,
) -> int:
    if turn_policy not in TURN_POLICIES:
        raise ValueError(f"unsupported MRAgent turn policy: {turn_policy}")
    if split == "main_test" and not allow_main_test:
        raise RuntimeError("main_test requires the explicit --allow-main-test flag")
    manifest, _, output_name = load_manifest(split)
    commit = git_commit(require_clean=True)
    _configure_runtime(turn_policy)
    input_root = _ensure_inputs(split, manifest)
    online = json.loads((input_root / "online.json").read_text(encoding="utf-8"))
    assert_online_only(online)
    by_id = {value["task_id"]: value for value in online}
    tasks = [_visible_task(by_id[task_id], turn_policy) for task_id in manifest["ids"]]
    output_root = (
        ROOT
        / "runs"
        / "scientific"
        / "mragent_baseline"
        / commit
        / output_name
        / turn_policy
    )
    config_value = _baseline_config(
        manifest=manifest,
        commit=commit,
        split=split,
        turn_policy=turn_policy,
    )
    config_hash = config_value["config_hash"]
    atomic_json(output_root / "config.json", config_value)
    results_path = output_root / "results.jsonl"
    complete = {row["task_id"]: row for row in jsonl_rows(results_path)}
    for row in complete.values():
        if row.get("config_hash") != config_hash or row.get("git_commit") != commit:
            raise ValueError("MRAgent baseline results mix commits or configurations")
    pending = [task for task in tasks if task["task_id"] not in complete]
    if limit is not None:
        pending = pending[:limit]
    usage_path = output_root / "usage.jsonl"
    failures = []
    repeated = None
    repeated_count = 0
    last_success = next(reversed(complete), None)
    started = perf_counter()
    for task in pending:
        try:
            value = _task_result(
                task,
                task_root=output_root / "tasks" / str(task["task_id"]),
                usage_path=usage_path,
                turn_policy=turn_policy,
            )
            row = {
                **value,
                "status": "complete",
                "protocol": PROTOCOL,
                "git_commit": commit,
                "config_hash": config_hash,
            }
            append_jsonl(results_path, row)
            complete[str(task["task_id"])] = row
            last_success = str(task["task_id"])
            repeated = None
            repeated_count = 0
            atomic_json(
                output_root / "progress.json",
                {
                    "status": "running",
                    "stage": f"MRAgent {split} {turn_policy}",
                    "completed": len(complete),
                    "expected": len(tasks),
                    "current_task": None,
                    "last_successful_task": last_success,
                    "elapsed_seconds": perf_counter() - started,
                },
            )
        except Exception as error:
            signature = (type(error).__name__, str(error))
            repeated_count = repeated_count + 1 if signature == repeated else 1
            repeated = signature
            failure = {
                "status": "incomplete",
                "task_id": task["task_id"],
                "git_commit": commit,
                "config_hash": config_hash,
                "error_type": signature[0],
                "error": signature[1],
                "last_successful_task": last_success,
            }
            append_jsonl(output_root / "failures.jsonl", failure)
            failures.append(failure)
            if repeated_count >= 2 or _consecutive_api_failures(usage_path) >= 5:
                break
    status = "complete" if len(complete) == len(tasks) and not failures else "incomplete"
    atomic_json(
        output_root / "progress.json",
        {
            "status": status,
            "stage": f"MRAgent {split} {turn_policy}",
            "completed": len(complete),
            "expected": len(tasks),
            "last_successful_task": last_success,
            "elapsed_seconds": perf_counter() - started,
            "failures": len(failures),
        },
    )
    if len(complete) == len(tasks):
        frozen = {
            "status": "frozen",
            "execution": "independent_mragent",
            "turn_policy": turn_policy,
            "split": split,
            "git_commit": commit,
            "config_hash": config_hash,
            "tasks": {
                task_id: {
                    "reader": row["reader"],
                    "bundles": row["bundles"],
                    "support_origins": row["support_origins"],
                    "api_usage": row.get("api_usage", []),
                }
                for task_id, row in complete.items()
            },
        }
        atomic_json(output_root / "frozen_baseline.json", frozen)
    if failures:
        raise RuntimeError(
            "MRAgent baseline pass has isolated failures: "
            + "; ".join(
                f"{failure['task_id']}={failure['error_type']}: {failure['error']}"
                for failure in failures
            )
        )
    return len(pending)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("development", "main_test"), required=True)
    parser.add_argument("--turn-policy", choices=TURN_POLICIES, required=True)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--allow-main-test", action="store_true")
    parser.add_argument("--replay-source-commit")
    args = parser.parse_args()
    if args.replay_source_commit:
        replay_completed(
            args.split,
            args.turn_policy,
            source_commit=args.replay_source_commit,
        )
        return
    run(
        args.split,
        args.turn_policy,
        limit=args.limit,
        allow_main_test=args.allow_main_test,
    )


if __name__ == "__main__":
    main()
