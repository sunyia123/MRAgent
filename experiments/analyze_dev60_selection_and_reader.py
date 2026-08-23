from __future__ import annotations

import argparse
import json
import subprocess
from dataclasses import asdict
from pathlib import Path
from time import perf_counter
from typing import Any, Mapping, Sequence

from adapters.memory.raw_turn_backend import RawTurnMemoryBackend
from experience_control.core.models import CandidatePool, MemoryBundle, OnlineTask
from experience_control.evaluation import (
    JudgeRunner,
    RoleTrackedMarkdownModel,
    UsageRecorder,
    compute_task_metrics,
)
from experience_control.evaluation.visible_evidence_audit import audit_from_payload
from experience_control.reader import ContentCachedReader, FixedReader
from experience_control.reporting.dev60_selection_analysis import (
    METHOD_ORDER,
    render_dev60_report,
    summarize_dev60,
)
from experience_control.reporting.task_artifacts import atomic_json, atomic_text
from experience_control.storage import CachedMarkdownModel
from experiments.run_longmemeval_context_mvp import (
    JUDGE_PROMPT_VERSION,
    READER_PROMPT_VERSION,
    ContextMvpConfig,
    _bundle_tokens,
    _ensure_development_inputs,
    _evaluation_loader,
    _messages_markdown,
    _reader_value,
    _real_model_factory,
    _reference_sources,
    _selected_sources,
    build_task_brief,
)
from experiments.run_longmemeval_nested import _official_evidence_bundles
from experiments.scientific_common import (
    MODEL_ID,
    ROOT,
    TEMPERATURE,
    append_jsonl,
    canonical_hash,
    git_commit,
    jsonl_rows,
    to_online_task,
)


PROTOCOL_VERSION = "longmemeval-dev60-selection-reader-analysis-v1"
DEV_MANIFEST = ROOT / "manifests" / "longmemeval_dev_60.json"
SOURCE_RUNS = (
    ROOT
    / "runs"
    / "scientific"
    / "context_mvp"
    / "cb6a7cf2cf4e9109f6ebdde15d56d420c517fb9c"
    / "dev12",
    ROOT
    / "runs"
    / "scientific"
    / "context_confirmation"
    / "2abf0aae9788963230dedacd4271ae988032254d"
    / "dev48",
)
NEW_METHODS = ("hybrid_top1", "hybrid_top2", "token_matched_prefix")
FINAL_REPORT = ROOT / "reports" / "LongMemEval_开发集集合选择与执行误差分解.md"
LIVE_REPORT = ROOT / "reports" / "live" / "LongMemEval_完整选择进度.md"
DATA_REPORT = ROOT / "reports" / "data" / "LongMemEval_dev60_failure_decomposition.json"


def output_root_for(commit: str) -> Path:
    return ROOT / "runs" / "scientific" / "dev60_analysis" / commit


def _tracked_clean_commit() -> str:
    subprocess.run(["git", "diff", "--quiet"], cwd=ROOT, check=True)
    subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=ROOT, check=True)
    return git_commit(require_clean=False)


def _source_rows() -> tuple[dict[str, Any], dict[str, Path]]:
    rows: dict[str, Any] = {}
    roots: dict[str, Path] = {}
    for source_root in SOURCE_RUNS:
        for row in jsonl_rows(source_root / "results.jsonl"):
            task_id = str(row["task_id"])
            if task_id in rows:
                raise ValueError(f"duplicate dev60 source task: {task_id}")
            rows[task_id] = row
            roots[task_id] = source_root
    return rows, roots


def _atomic_jsonl(path: Path, rows: Sequence[Mapping[str, object]]) -> None:
    atomic_text(
        path,
        "".join(
            json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"
            for row in rows
        ),
    )


def _seed_cache(target: Path, sources: Sequence[Path]) -> None:
    existing = {
        str(row["cache_key"])
        for row in jsonl_rows(target)
        if row.get("cache_key")
    }
    for source in sources:
        for row in jsonl_rows(source):
            key = str(row.get("cache_key", ""))
            if key and key not in existing:
                append_jsonl(target, row)
                existing.add(key)


def _prefix_within_budget(
    candidates: Sequence[MemoryBundle], token_budget: int
) -> tuple[MemoryBundle, ...]:
    selected: list[MemoryBundle] = []
    used = 0
    for candidate in candidates:
        candidate_tokens = _bundle_tokens((candidate,))
        if used + candidate_tokens > token_budget:
            break
        selected.append(candidate)
        used += candidate_tokens
    return tuple(selected)


class Dev60SelectionReaderAnalysis:
    def __init__(
        self,
        *,
        commit: str,
        online_tasks: Sequence[OnlineTask],
        evaluation_loader,
        model_factory,
        task_ids: Sequence[str],
    ):
        self.commit = commit
        self.output_root = output_root_for(commit)
        self.online_tasks = tuple(online_tasks)
        self.by_task = {task.task_id: task for task in self.online_tasks}
        self.evaluation_loader = evaluation_loader
        self.model_factory = model_factory
        self.task_ids = tuple(task_ids)
        self.source_rows, self.source_roots = _source_rows()
        if set(self.task_ids) != set(self.source_rows):
            raise ValueError("dev12 and dev48 source runs do not exactly cover dev60")
        self.usage = UsageRecorder(self.output_root / "usage.jsonl")
        self.reader_cache = self.output_root / "cache" / "reader_results.jsonl"
        self.judge_cache = self.output_root / "cache" / "judge_results.jsonl"
        self.config = {
            "protocol_version": PROTOCOL_VERSION,
            "git_commit": commit,
            "source_runs": [path.relative_to(ROOT).as_posix() for path in SOURCE_RUNS],
            "model_id": MODEL_ID,
            "temperature": TEMPERATURE,
            "reader_prompt_version": READER_PROMPT_VERSION,
            "judge_prompt_version": JUDGE_PROMPT_VERSION,
            "methods": list(NEW_METHODS),
            "token_matched_reference": "set_with_context.selected_token_count",
        }
        self.config_hash = canonical_hash(self.config)
        self._initialize()

    def _initialize(self) -> None:
        self.output_root.mkdir(parents=True, exist_ok=True)
        config_path = self.output_root / "config.json"
        if config_path.exists() and json.loads(config_path.read_text(encoding="utf-8")) != self.config:
            raise ValueError("dev60 analysis run contains a different configuration")
        atomic_json(config_path, self.config)
        atomic_text(self.output_root / "git_commit.txt", self.commit)
        atomic_text(self.output_root / "protocol_version.txt", PROTOCOL_VERSION)
        _seed_cache(
            self.reader_cache,
            [root / "cache" / "reader_results.jsonl" for root in SOURCE_RUNS],
        )
        _seed_cache(
            self.judge_cache,
            [root / "cache" / "judge_results.jsonl" for root in SOURCE_RUNS],
        )
        index = []
        for task_id in self.task_ids:
            row = self.source_rows[task_id]
            root = self.source_roots[task_id]
            index.append(
                {
                    "task_id": task_id,
                    "source_run": root.relative_to(ROOT).as_posix(),
                    "source_commit": row["git_commit"],
                    "candidate_pool_path": (root / "tasks" / task_id / "candidate_pool.json").relative_to(ROOT).as_posix(),
                    "method_result_path": (root / "tasks" / task_id / "methods").relative_to(ROOT).as_posix(),
                    "question_type": row["candidate_diagnostic"]["question_type"],
                }
            )
        _atomic_jsonl(self.output_root / "dev60_index.jsonl", index)

    def _model(self, task_id: str, role: str):
        return self.model_factory(task_id, role)

    def _reader(
        self,
        task: OnlineTask,
        method: str,
        bundles: Sequence[MemoryBundle],
    ) -> dict[str, object]:
        tracked = RoleTrackedMarkdownModel(
            self._model(task.task_id, f"reader:{method}"),
            task_id=task.task_id,
            role=f"reader:{method}",
            usage_recorder=self.usage,
            evidence_target="LongMemEval dev60 matched-budget and evidence-upper-bound analysis",
        )
        cached = CachedMarkdownModel(
            tracked,
            self.output_root / "raw_trace.jsonl",
            model_id=MODEL_ID,
            prompt_version=READER_PROMPT_VERSION,
        )
        reader = ContentCachedReader(
            cached,
            self.reader_cache,
            model_id=MODEL_ID,
            temperature=TEMPERATURE,
            max_retries=2,
            prompt_version=READER_PROMPT_VERSION,
            locale="en-US",
            include_usage_metadata=False,
        )
        return _reader_value(reader.answer(build_task_brief(task), bundles))

    def _judge(
        self,
        task: OnlineTask,
        method: str,
        reference_answer: str,
        predicted_answer: str,
    ):
        return JudgeRunner(
            self._model(task.task_id, f"judge:{method}"),
            self.judge_cache,
            usage_recorder=self.usage,
            temperature=TEMPERATURE,
            max_parse_retries=2,
            judge_id="fixed-markdown-judge",
            model_id=MODEL_ID,
            usage_role=f"judge:{method}",
            evidence_target="LongMemEval dev60 offline matched-budget evaluation",
        ).evaluate_offline(
            task_id=f"{task.task_id}:{method}",
            question=task.question,
            reference_answer=reference_answer,
            predicted_answer=predicted_answer,
            language="en-US",
        )

    def _method_result(
        self,
        task: OnlineTask,
        method: str,
        bundles: Sequence[MemoryBundle],
        reference_answer: str,
        reference_sessions: Sequence[str],
        reference_turns: Sequence[str],
        reader: Mapping[str, object],
    ) -> dict[str, object]:
        judge = self._judge(task, method, reference_answer, str(reader["answer"]))
        sessions, turns = _selected_sources(bundles)
        metrics = compute_task_metrics(
            task_id=f"{task.task_id}:{method}",
            predicted_answer=str(reader["answer"]),
            reference_answer=reference_answer,
            judge_result=judge,
            predicted_session_ids=sessions,
            reference_session_ids=reference_sessions,
            predicted_turn_ids=turns,
            reference_turn_ids=reference_turns,
        )
        return {
            "selected_memory_ids": [bundle.memory_id for bundle in bundles],
            "selected_token_count": _bundle_tokens(bundles),
            "reader": dict(reader),
            "judge": asdict(judge),
            "metrics": asdict(metrics),
        }

    def _write_method_artifacts(
        self,
        task: OnlineTask,
        method: str,
        bundles: Sequence[MemoryBundle],
        value: Mapping[str, object],
        reference_answer: str,
    ) -> None:
        root = self.output_root / "tasks" / task.task_id / "methods" / method
        brief = build_task_brief(task)
        atomic_json(root / "final_set.json", {
            "selected_memory_ids": list(value["selected_memory_ids"]),
            "selected_token_count": value["selected_token_count"],
        })
        reader_messages = FixedReader.render_messages(
            brief,
            bundles,
            locale="en-US",
            include_usage_metadata=False,
        )
        atomic_text(root / "reader_prompt.md", _messages_markdown(reader_messages))
        atomic_text(root / "reader_response.md", str(value["reader"]["raw_response"]))
        atomic_json(root / "reader_result.json", value["reader"])
        judge_messages = JudgeRunner.render_messages(
            task.question,
            reference_answer,
            str(value["reader"]["answer"]),
            "en-US",
        )
        atomic_text(root / "judge_prompt.md", _messages_markdown(judge_messages))
        atomic_text(root / "judge_response.md", str(value["judge"]["raw_response"]))
        atomic_json(root / "judge_result.json", value["judge"])
        atomic_json(root / "metrics.json", value["metrics"])

    def _run_task(self, task: OnlineTask) -> dict[str, object]:
        started = perf_counter()
        source = self.source_rows[task.task_id]
        pool = CandidatePool.from_dict(source["candidate_pool"])
        context_budget = int(
            source["methods"]["set_with_context"]["selected_token_count"]
        )
        sets = {
            "hybrid_top1": pool.candidates[:1],
            "hybrid_top2": pool.candidates[:2],
            "token_matched_prefix": _prefix_within_budget(
                pool.candidates, context_budget
            ),
        }
        readers = {
            method: self._reader(task, method, bundles)
            for method, bundles in sets.items()
        }
        label = self.evaluation_loader(task.task_id)
        reference_answer = str(label["answer"])
        reference_sessions, reference_turns = _reference_sources(task, label)
        methods = {
            method: self._method_result(
                task,
                method,
                bundles,
                reference_answer,
                reference_sessions,
                reference_turns,
                readers[method],
            )
            for method, bundles in sets.items()
        }
        for method, bundles in sets.items():
            self._write_method_artifacts(
                task, method, bundles, methods[method], reference_answer
            )

        selector_requires_upper_bound = any(
            (
                source["methods"][method]["metrics"]["turn_evidence_recall"]
                if reference_turns
                else source["methods"][method]["metrics"]["session_evidence_recall"]
            )
            == 1.0
            and not source["methods"][method]["metrics"]["judge_correct"]
            for method in ("set_without_context", "set_with_context")
        )
        upper_bound = None
        if selector_requires_upper_bound:
            official = _official_evidence_bundles(
                RawTurnMemoryBackend().build(task),
                reference_sessions,
                reference_turns,
            )
            upper_reader = self._reader(task, "official_evidence_upper_bound", official)
            upper_bound = self._method_result(
                task,
                "official_evidence_upper_bound",
                official,
                reference_answer,
                reference_sessions,
                reference_turns,
                upper_reader,
            )
            self._write_method_artifacts(
                task,
                "official_evidence_upper_bound",
                official,
                upper_bound,
                reference_answer,
            )
        return {
            "status": "complete",
            "protocol_version": PROTOCOL_VERSION,
            "git_commit": self.commit,
            "config_hash": self.config_hash,
            "task_id": task.task_id,
            "source_run": self.source_roots[task.task_id].relative_to(ROOT).as_posix(),
            "methods": methods,
            "official_evidence_upper_bound": upper_bound,
            "elapsed_seconds": perf_counter() - started,
        }

    def _method_prompt(self, task_id: str, method: str) -> str:
        if method in NEW_METHODS or method == "official_evidence_upper_bound":
            root = self.output_root
        else:
            root = self.source_roots[task_id]
        return (
            root / "tasks" / task_id / "methods" / method / "reader_prompt.md"
        ).read_text(encoding="utf-8")

    def _analysis_rows(self, matched: Mapping[str, Mapping[str, object]]) -> list[dict[str, object]]:
        rows = []
        for task_id in self.task_ids:
            if task_id not in matched:
                continue
            source = self.source_rows[task_id]
            match = matched[task_id]
            combined = {
                **source["methods"],
                **match["methods"],
            }
            method_rows: dict[str, object] = {}
            for method in METHOD_ORDER:
                value = combined[method]
                audit = audit_from_payload(
                    candidate_pool=source["candidate_pool"],
                    method=value,
                    reader_prompt=self._method_prompt(task_id, method),
                    reference_turn_ids=source["candidate_diagnostic"]["reference_turn_ids"],
                    reference_session_ids=source["candidate_diagnostic"]["reference_session_ids"],
                )
                method_rows[method] = {
                    "judge_correct": bool(value["metrics"]["judge_correct"]),
                    "answer_f1": float(value["metrics"]["answer_f1"]),
                    "selected_items": len(value["selected_memory_ids"]),
                    "selected_tokens": int(value["selected_token_count"]),
                    "parent_evidence_recall": audit.parent_recall,
                    "visible_evidence_recall": audit.visible_recall,
                    "citation_recall": audit.citation_recall,
                    "audit": audit.to_dict(),
                }
            upper = match.get("official_evidence_upper_bound")
            upper_summary = None
            if upper is not None:
                upper_summary = {
                    "judge_correct": bool(upper["metrics"]["judge_correct"]),
                    "answer_f1": float(upper["metrics"]["answer_f1"]),
                    "selected_items": len(upper["selected_memory_ids"]),
                    "selected_tokens": int(upper["selected_token_count"]),
                }
            rows.append(
                {
                    "task_id": task_id,
                    "question_type": source["candidate_diagnostic"]["question_type"],
                    "source_run": match["source_run"],
                    "candidate_evidence_recall": source["candidate_diagnostic"]["candidate_evidence_recall"],
                    "methods": method_rows,
                    "official_evidence_upper_bound": upper_summary,
                }
            )
        return rows

    def _write_analysis(self, matched: Mapping[str, Mapping[str, object]]) -> None:
        rows = self._analysis_rows(matched)
        _atomic_jsonl(self.output_root / "visible_evidence_results.jsonl", rows)
        summary = summarize_dev60(rows)
        atomic_json(DATA_REPORT, {"summary": summary, "tasks": rows})
        report = render_dev60_report(rows, summary)
        atomic_text(LIVE_REPORT, report)
        if len(rows) == len(self.task_ids):
            atomic_text(FINAL_REPORT, report)

    def run(self, *, requested_ids: Sequence[str] | None = None) -> int:
        current = _tracked_clean_commit()
        if current != self.commit:
            raise RuntimeError("current commit differs from dev60 analysis run")
        existing_rows = jsonl_rows(self.output_root / "matched_budget_results.jsonl")
        complete = {str(row["task_id"]): row for row in existing_rows}
        requested = set(requested_ids or self.task_ids)
        unknown = requested.difference(self.task_ids)
        if unknown:
            raise ValueError(f"tasks outside frozen dev60: {sorted(unknown)}")
        failures = 0
        started = perf_counter()
        for task_id in self.task_ids:
            if task_id not in requested or task_id in complete:
                continue
            atomic_json(
                self.output_root / "progress.json",
                {
                    "status": "running",
                    "stage": "LongMemEval dev60 matched-budget and Reader-visible analysis",
                    "completed": len(complete),
                    "expected": len(self.task_ids),
                    "current_task": task_id,
                    "failed": failures,
                    "elapsed_seconds": perf_counter() - started,
                    "git_commit": self.commit,
                },
            )
            try:
                row = self._run_task(self.by_task[task_id])
                append_jsonl(self.output_root / "matched_budget_results.jsonl", row)
                complete[task_id] = row
            except Exception as error:
                failures += 1
                append_jsonl(
                    self.output_root / "failures.jsonl",
                    {
                        "task_id": task_id,
                        "git_commit": self.commit,
                        "error_type": type(error).__name__,
                        "error": str(error),
                    },
                )
            self._write_analysis(complete)
        self._write_analysis(complete)
        atomic_json(
            self.output_root / "progress.json",
            {
                "status": "complete" if len(complete) == len(self.task_ids) else "incomplete",
                "stage": "LongMemEval dev60 matched-budget and Reader-visible analysis",
                "completed": len(complete),
                "expected": len(self.task_ids),
                "current_task": None,
                "failed": failures,
                "elapsed_seconds": perf_counter() - started,
                "git_commit": self.commit,
            },
        )
        return 0 if len(complete) == len(self.task_ids) else 1


def run_cli(*, task_ids: Sequence[str] | None = None) -> int:
    manifest = json.loads(DEV_MANIFEST.read_text(encoding="utf-8"))
    if manifest.get("status") != "frozen" or manifest.get("split") != "development":
        raise ValueError("LongMemEval dev60 manifest must be frozen development data")
    commit = _tracked_clean_commit()
    input_root = _ensure_development_inputs(manifest)
    online_values = json.loads((input_root / "online.json").read_text(encoding="utf-8"))
    by_id = {str(value["task_id"]): value for value in online_values}
    ordered = tuple(to_online_task(by_id[task_id]) for task_id in manifest["ids"])
    runner = Dev60SelectionReaderAnalysis(
        commit=commit,
        online_tasks=ordered,
        evaluation_loader=_evaluation_loader(input_root / "evaluation.json"),
        model_factory=_real_model_factory(),
        task_ids=manifest["ids"],
    )
    return runner.run(requested_ids=task_ids)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--task-id", action="append", dest="task_ids")
    args = parser.parse_args()
    raise SystemExit(run_cli(task_ids=args.task_ids))


if __name__ == "__main__":
    main()
