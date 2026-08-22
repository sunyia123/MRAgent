from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field, replace
from itertools import cycle
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from experience_control.core.config import PROMPT_VERSIONS, SelectionConfig
from experience_control.core.models import (
    CandidatePool,
    MemoryBundle,
    OnlineTask,
    TaskBrief,
)
from experience_control.evaluation import (
    RoleTrackedMarkdownModel,
    UsageRecorder,
    compute_task_metrics,
)
from experience_control.reader.fixed import FixedReader
from experience_control.rendering.memory_card import render_memory_card
from experience_control.rendering.task_brief import render_task_brief
from experience_control.selection.controller import (
    SelectionController,
    build_selection_controller,
)
from experience_control.selection.token_counter import TOKEN_COUNTER_VERSION
from experience_control.storage.candidate_pool_store import CandidatePoolStore
from experience_control.task.brief_builder import TaskBriefBuilder, TaskBriefResult
from experiments.freeze_candidate_pools import assert_online_only, expected_pool_task_id


METHODS = ("D0", "D1", "D2", "D3", "D4", "D5", "D6")
METHOD_MODES = {
    "D0": "no_memory",
    "D1": "similarity_topk",
    "D2": "frozen_mragent_fullturn",
    "D3": "pointwise",
    "D4": "set_conditioned",
    "D5": "pair_aware",
    "D6": "call_budget_control",
}


@dataclass(frozen=True)
class LongMemEvalMethodConfig:
    method: str
    selection: SelectionConfig = field(default_factory=SelectionConfig)
    reader_temperature: float = 0.1
    reader_max_retries: int = 2

    def __post_init__(self) -> None:
        if self.method not in METHODS:
            raise ValueError(f"unsupported LongMemEval method: {self.method}")
        if not 0 <= self.reader_max_retries <= 2:
            raise ValueError("reader_max_retries must be between 0 and 2")
        expected = METHOD_MODES[self.method]
        if self.method in {"D1", "D3", "D4", "D5", "D6"}:
            if self.selection.mode != expected:
                raise ValueError(
                    f"{self.method} requires selection.mode={expected}"
                )

    def to_dict(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "selection": asdict(self.selection),
            "reader_temperature": self.reader_temperature,
            "reader_max_retries": self.reader_max_retries,
        }


def default_method_configs() -> dict[str, LongMemEvalMethodConfig]:
    return {
        "D0": LongMemEvalMethodConfig("D0"),
        "D1": LongMemEvalMethodConfig(
            "D1", SelectionConfig(mode="similarity_topk")
        ),
        "D2": LongMemEvalMethodConfig("D2"),
        "D3": LongMemEvalMethodConfig("D3", SelectionConfig(mode="pointwise")),
        "D4": LongMemEvalMethodConfig(
            "D4", SelectionConfig(mode="set_conditioned")
        ),
        "D5": LongMemEvalMethodConfig("D5", SelectionConfig(mode="pair_aware")),
        "D6": LongMemEvalMethodConfig(
            "D6", SelectionConfig(mode="call_budget_control")
        ),
    }


def load_frozen_longmemeval_manifest(
    path: str | Path, *, expected_split: str = "development"
) -> dict[str, Any]:
    manifest = json.loads(Path(path).read_text(encoding="utf-8"))
    boundary = manifest.get("freeze_boundary", {})
    valid_development = (
        expected_split == "development"
        and manifest.get("split") == "development"
        and manifest.get("status") == "frozen"
        and boundary.get("development_only") is True
    )
    valid_main_test = (
        expected_split == "main_test"
        and manifest.get("split") == "main_test"
        and manifest.get("status") == "frozen_unseen"
        and boundary.get("unseen_main_test") is True
        and boundary.get("allowed_for_prompt_or_threshold_tuning") is False
    )
    if manifest.get("dataset") != "LongMemEval" or not (
        valid_development or valid_main_test
    ):
        requirement = (
            "development-only" if expected_split == "development" else "unseen main-test"
        )
        raise ValueError(
            f"LongMemEval control runner requires a frozen {requirement} manifest"
        )
    ids = manifest.get("ids")
    if not isinstance(ids, list) or not ids or len(ids) != len(set(ids)):
        raise ValueError("manifest must contain unique non-empty ids")
    if any(not isinstance(task_id, str) or not task_id for task_id in ids):
        raise ValueError("manifest ids must be non-empty strings")
    return manifest


def load_frozen_development_manifest(path: str | Path) -> dict[str, Any]:
    return load_frozen_longmemeval_manifest(path, expected_split="development")


class _AppendOnlyArtifactLog:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    def records(self) -> tuple[dict[str, Any], ...]:
        if not self.path.exists():
            return ()
        records = []
        for line_number, line in enumerate(
            self.path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if not line.strip():
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as error:
                raise ValueError(
                    f"invalid append-only artifact at line {line_number}"
                ) from error
        return tuple(records)

    def append(self, record: Mapping[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as output:
            output.write(json.dumps(dict(record), ensure_ascii=False) + "\n")

    def cached_online(
        self, task_id: str, method: str, config_hash: str, input_hash: str
    ) -> dict[str, Any] | None:
        matches = [
            record
            for record in self.records()
            if record.get("phase") == "online"
            and record.get("task_id") == task_id
            and record.get("method") == method
            and record.get("config_hash") == config_hash
            and record.get("input_hash") == input_hash
        ]
        if len(matches) > 1:
            raise ValueError("duplicate immutable online cache entries")
        return matches[0] if matches else None

    def latest_online(self, task_id: str, method: str) -> dict[str, Any] | None:
        matches = [
            record
            for record in self.records()
            if record.get("phase") == "online"
            and record.get("task_id") == task_id
            and record.get("method") == method
        ]
        return matches[-1] if matches else None

    def cached_offline(
        self, run_task_id: str, config_hash: str, input_hash: str
    ) -> dict[str, Any] | None:
        matches = [
            record
            for record in self.records()
            if record.get("phase") == "offline_evaluation"
            and record.get("run_task_id") == run_task_id
            and record.get("config_hash") == config_hash
            and record.get("input_hash") == input_hash
        ]
        if len(matches) > 1:
            raise ValueError("duplicate immutable offline cache entries")
        return matches[0] if matches else None


ModelFactory = Callable[[str, str], Any]


class LongMemEvalControlRunner:
    """Development-only D0-D6 orchestration with a hard online/eval boundary."""

    def __init__(
        self,
        *,
        manifest_path: str | Path,
        adapter: Any,
        candidate_pool_dir: str | Path,
        raw_log_path: str | Path,
        usage_log_path: str | Path,
        model_factory: ModelFactory,
        method_configs: Mapping[str, LongMemEvalMethodConfig] | None = None,
        frozen_fullturn_path: str | Path | None = None,
        judge_runner: Any | None = None,
        condition_names: Mapping[str, str] | None = None,
        run_metadata: Mapping[str, object] | None = None,
        expected_split: str = "development",
    ):
        # No files, adapter data, or model providers are read/created here. The
        # manifest gate is deliberately the first operation in run().
        self.manifest_path = Path(manifest_path)
        self.adapter = adapter
        self.candidate_pool_dir = Path(candidate_pool_dir)
        self.artifacts = _AppendOnlyArtifactLog(raw_log_path)
        self.usage_recorder = UsageRecorder(usage_log_path)
        self.model_factory = model_factory
        self.method_configs = dict(method_configs or default_method_configs())
        self.frozen_fullturn_path = (
            None if frozen_fullturn_path is None else Path(frozen_fullturn_path)
        )
        self.judge_runner = judge_runner
        self.condition_names = {
            method: method for method in METHODS
        } | dict(condition_names or {})
        if set(self.condition_names) != set(METHODS):
            raise ValueError("condition_names must cover exactly D0-D6")
        if len(set(self.condition_names.values())) != len(METHODS):
            raise ValueError("condition_names must be unique")
        self.run_metadata = dict(run_metadata or {})
        if expected_split not in {"development", "main_test"}:
            raise ValueError("expected_split must be development or main_test")
        self.expected_split = expected_split

    def run(self, methods: Sequence[str] = METHODS) -> dict[str, Any]:
        manifest = load_frozen_longmemeval_manifest(
            self.manifest_path, expected_split=self.expected_split
        )
        requested = tuple(methods)
        if not requested or any(method not in METHODS for method in requested):
            raise ValueError("methods must be a non-empty subset of D0-D6")
        if len(requested) != len(set(requested)):
            raise ValueError("methods must not contain duplicates")
        for method in requested:
            config = self.method_configs.get(method)
            if config is None or config.method != method:
                raise ValueError(f"missing or mismatched method config for {method}")

        manifest_ids = tuple(manifest["ids"])
        tasks = self._load_online_tasks(set(manifest_ids))
        tasks_by_id = {task.task_id: task for task in tasks}
        if set(tasks_by_id) != set(manifest_ids):
            raise ValueError("adapter online_tasks do not exactly match the manifest")

        fullturn = self._load_frozen_fullturn() if "D2" in requested else None
        pools = self._load_pools(tasks) if any(m != "D0" for m in requested) else {}
        online_results: list[dict[str, Any]] = []
        for method in requested:
            config = self.method_configs[method]
            for task_id in manifest_ids:
                task = tasks_by_id[task_id]
                pool = pools.get(task_id)
                online_results.append(
                    self._run_or_replay(task, method, config, pool, fullturn)
                )

        # This is the first point where official answers/evidence/type may be
        # loaded: every Reader result (or immutable replay) already exists.
        eval_labels = self.adapter.eval_labels(set(manifest_ids))
        if set(eval_labels) != set(manifest_ids):
            raise ValueError("adapter eval_labels do not exactly match the manifest")
        offline_results = self._evaluate_completed_results(
            online_results, tasks_by_id, pools, eval_labels
        )
        return {
            "dataset": "LongMemEval",
            "split": self.expected_split,
            "methods": list(requested),
            "online_results": online_results,
            "offline_results": offline_results,
            "eval_labels": eval_labels,
        }

    def _evaluate_completed_results(
        self,
        online_results: Sequence[Mapping[str, Any]],
        tasks_by_id: Mapping[str, OnlineTask],
        pools: Mapping[str, CandidatePool],
        eval_labels: Mapping[str, Mapping[str, Any]],
    ) -> list[dict[str, Any]]:
        offline_results = []
        for online in online_results:
            benchmark_task_id = str(online["task_id"])
            run_task_id = str(online["run_task_id"])
            cached = self.artifacts.cached_offline(
                run_task_id,
                str(online["config_hash"]),
                str(online["input_hash"]),
            )
            if cached is not None:
                offline_results.append({**cached, "cache_replay": True})
                continue
            task = tasks_by_id[benchmark_task_id]
            labels = eval_labels[benchmark_task_id]
            reference_answer = str(labels["answer"])
            predicted_answer = str(online["reader_result"]["answer"])
            judge_result = None
            if self.judge_runner is not None:
                judge_result = self.judge_runner.evaluate_offline(
                    task_id=run_task_id,
                    question=task.question,
                    reference_answer=reference_answer,
                    predicted_answer=predicted_answer,
                )

            by_memory_id = {
                bundle.memory_id: bundle
                for bundle in pools.get(
                    benchmark_task_id,
                    CandidatePool(benchmark_task_id, (), 0, "none", "none"),
                ).candidates
            }
            selected = tuple(
                by_memory_id[memory_id]
                for memory_id in online["selected_memory_ids"]
                if memory_id in by_memory_id
            )
            predicted_turn_ids = {
                turn_id for bundle in selected for turn_id in bundle.source_turn_ids
            }
            session_by_official_id = {
                str(session.get("session_id")): int(session["session_index"])
                for session in task.sessions
            }
            official_by_index = {
                int(session["session_index"]): str(session.get("session_id"))
                for session in task.sessions
            }
            predicted_session_ids = {
                official_by_index[int(value[1:])]
                for bundle in selected
                for value in bundle.source_session_ids
                if value.startswith("D")
                and value[1:].isdigit()
                and int(value[1:]) in official_by_index
            }
            reference_turn_ids = {
                f"D{session_by_official_id[str(item['session_id'])]}:{int(item['turn_index'])}"
                for item in labels.get("turn_evidence", ())
                if str(item.get("session_id")) in session_by_official_id
            }
            metrics = compute_task_metrics(
                task_id=run_task_id,
                predicted_answer=predicted_answer,
                reference_answer=reference_answer,
                judge_result=judge_result,
                predicted_session_ids=predicted_session_ids,
                reference_session_ids=labels.get("answer_session_ids", ()),
                predicted_turn_ids=predicted_turn_ids,
                reference_turn_ids=reference_turn_ids,
            )
            record = {
                "phase": "offline_evaluation",
                "run_task_id": run_task_id,
                "benchmark_task_id": benchmark_task_id,
                "method": online["method"],
                "condition_id": online["condition_id"],
                **asdict(metrics),
                "config_hash": online["config_hash"],
                "input_hash": online["input_hash"],
                "prompt_version": json.dumps(
                    PROMPT_VERSIONS, ensure_ascii=False, sort_keys=True
                ),
                "raw_trace_path": str(self.artifacts.path.resolve()),
                "run_metadata": self.run_metadata,
                "cache_replay": False,
            }
            self.artifacts.append(record)
            offline_results.append(record)
        return offline_results

    def _load_online_tasks(self, ids: set[str]) -> list[OnlineTask]:
        tasks = self.adapter.online_tasks(ids)
        for task in tasks:
            if not isinstance(task, OnlineTask):
                raise TypeError("adapter online_tasks must return OnlineTask objects")
            assert_online_only(asdict(task), f"online_task[{task.task_id}]")
        return tasks

    def _load_pools(self, tasks: Sequence[OnlineTask]) -> dict[str, CandidatePool]:
        store = CandidatePoolStore()
        json_paths = tuple(sorted(self.candidate_pool_dir.glob("*.json")))
        pools: dict[str, CandidatePool] = {}
        for task in tasks:
            safe_task = asdict(task)
            expected_ids = {task.task_id, expected_pool_task_id(safe_task)}
            matches = [path for path in json_paths if path.stem in expected_ids]
            if len(matches) != 1:
                raise ValueError(
                    f"expected one frozen candidate pool for {task.task_id}, found {len(matches)}"
                )
            pool = store.load(matches[0])
            assert_online_only(pool.to_dict(), f"candidate_pool[{task.task_id}]")
            if pool.task_id not in expected_ids:
                raise ValueError("frozen pool identity does not match online task")
            if len(pool.candidates) > pool.candidate_k:
                raise ValueError("frozen pool exceeds candidate_k")
            pools[task.task_id] = pool
        return pools

    def _load_frozen_fullturn(self) -> dict[str, Any]:
        if self.frozen_fullturn_path is None:
            raise ValueError("D2 requires a frozen full-turn artifact")
        artifact = json.loads(self.frozen_fullturn_path.read_text(encoding="utf-8"))
        if (
            artifact.get("status") != "frozen"
            or artifact.get("split") != self.expected_split
            or (
                self.expected_split == "development"
                and artifact.get("development_only") is not True
            )
            or (
                self.expected_split == "main_test"
                and artifact.get("unseen_main_test") is not True
            )
            or artifact.get("turn_policy") not in {"full", "full-turn", "fullturn"}
        ):
            raise ValueError("D2 accepts only frozen development full-turn artifacts")
        tasks = artifact.get("tasks")
        if not isinstance(tasks, dict):
            raise ValueError("frozen full-turn artifact must contain tasks")
        assert_online_only(tasks, "frozen_fullturn.tasks")
        return artifact

    def _run_or_replay(
        self,
        task: OnlineTask,
        method: str,
        config: LongMemEvalMethodConfig,
        pool: CandidatePool | None,
        fullturn: Mapping[str, Any] | None,
    ) -> dict[str, Any]:
        config_hash = self._config_hash(config)
        condition_id = self.condition_names[method]
        run_task_id = f"{condition_id}:{task.task_id}"
        input_hash = self._input_hash(task, pool, fullturn if method == "D2" else None)
        cached = self.artifacts.cached_online(
            task.task_id, method, config_hash, input_hash
        )
        if cached is not None:
            return {**cached, "cache_replay": True}

        pool_task_id = task.task_id if pool is None else pool.task_id
        selector_model = None
        if method in {"D3", "D4", "D5", "D6"}:
            selector_model = RoleTrackedMarkdownModel(
                self.model_factory("selector", task.task_id),
                task_id=run_task_id,
                role="selector",
                usage_recorder=self.usage_recorder,
            )
            brief = TaskBriefBuilder(
                selector_model,
                temperature=config.selection.selector_temperature,
                max_parse_retries=config.selection.max_parse_retries,
            ).build(
                task.question,
                temporal_anchor=task.temporal_anchor,
                task_id=pool_task_id,
            )
        else:
            brief = self._baseline_brief(task, pool_task_id)

        selected, selection_trace, extra_markdown = self._select(
            task, brief, method, config, pool, fullturn, selector_model
        )
        reader_model = RoleTrackedMarkdownModel(
            self.model_factory("reader", task.task_id),
            task_id=run_task_id,
            role="reader",
            usage_recorder=self.usage_recorder,
        )
        reader = FixedReader(
            reader_model,
            temperature=config.reader_temperature,
            max_retries=config.reader_max_retries,
        ).answer(brief.task_brief, selected)
        selector_calls = brief.model_call_count + int(
            selection_trace.get("model_call_count", 0)
        ) + len(extra_markdown)
        record = {
            "phase": "online",
            "task_id": task.task_id,
            "run_task_id": run_task_id,
            "method": method,
            "condition_id": condition_id,
            "mode": METHOD_MODES[method],
            "config_hash": config_hash,
            "input_hash": input_hash,
            "prompt_versions": dict(PROMPT_VERSIONS),
            "budget_signature": self._budget_signature(config),
            "task_brief": brief.to_dict(),
            "selection_trace": selection_trace,
            "extra_relevance_markdown": extra_markdown,
            "selected_memory_ids": [bundle.memory_id for bundle in selected],
            "selector_call_count": selector_calls,
            "reader_result": asdict(reader),
            "cache_replay": False,
            "run_metadata": self.run_metadata,
        }
        if method == "D6":
            target = int(record["selection_trace"]["d5_actual_selector_calls"])
            if selector_calls != target:
                raise RuntimeError("D6 actual selector calls do not match D5")
        self.artifacts.append(record)
        return record

    @staticmethod
    def _baseline_brief(task: OnlineTask, task_id: str) -> TaskBriefResult:
        raw = (
            f"目标：回答当前问题：{task.question}\n\n"
            "已经确认：\n- 仅确认问题文本与时间锚点\n\n"
            "仍需查清：\n- 依据当前方法允许使用的记忆确定答案\n\n"
            "需要排除：\n- 不使用标准答案或离线评价信息"
        )
        return TaskBriefResult(
            task_brief=TaskBrief(
                task_id=task_id,
                objective=f"回答当前问题：{task.question}",
                known_information=("仅确认问题文本与时间锚点",),
                unresolved_requirements=("依据当前方法允许使用的记忆确定答案",),
                exclusions=("不使用标准答案或离线评价信息",),
                temporal_anchor=task.temporal_anchor,
                raw_question=task.question,
            ),
            raw_markdown=raw,
            raw_attempts=(),
        )

    def _select(
        self,
        task: OnlineTask,
        brief: Any,
        method: str,
        config: LongMemEvalMethodConfig,
        pool: CandidatePool | None,
        fullturn: Mapping[str, Any] | None,
        selector_model: Any | None,
    ) -> tuple[tuple[MemoryBundle, ...], dict[str, Any], list[str]]:
        if method == "D0":
            return (), {"mode": "no_memory", "model_call_count": 0}, []
        if pool is None:
            raise ValueError(f"{method} requires a frozen candidate pool")
        if method == "D2":
            assert fullturn is not None
            task_result = fullturn["tasks"].get(task.task_id)
            if not isinstance(task_result, dict):
                raise ValueError(f"D2 has no frozen result for {task.task_id}")
            ids = task_result.get("selected_memory_ids")
            if not isinstance(ids, list) or len(ids) != len(set(ids)):
                raise ValueError("D2 selected_memory_ids must be a unique list")
            by_id = {bundle.memory_id: bundle for bundle in pool.candidates}
            if any(memory_id not in by_id for memory_id in ids):
                raise ValueError("D2 frozen result references memory outside its pool")
            selected = tuple(by_id[memory_id] for memory_id in ids)
            return selected, {
                "mode": "frozen_mragent_fullturn",
                "model_call_count": 0,
                "frozen_selected_memory_ids": ids,
            }, []

        if method == "D6":
            assert selector_model is not None
            return self._run_d6(task, brief, config, pool, selector_model)

        if method == "D1":
            pool = CandidatePool(
                task_id=pool.task_id,
                candidates=tuple(
                    sorted(
                        pool.candidates,
                        key=lambda bundle: -float(
                            bundle.retrieval_scores.get("embedding", float("-inf"))
                        ),
                    )
                ),
                candidate_k=pool.candidate_k,
                retrieval_policy=pool.retrieval_policy,
                source_commit=pool.source_commit,
            )

        if method in {"D3", "D4", "D5"} and selector_model is None:
            raise RuntimeError("model-based selection requires a selector model")
        controller = self._controller(config.selection, selector_model)
        selection = controller.run(brief.task_brief, pool)
        return selection.selected_bundles, selection.to_dict(), []

    @staticmethod
    def _controller(config: SelectionConfig, model: Any) -> SelectionController:
        return build_selection_controller(config, model)

    def _run_d6(
        self,
        task: OnlineTask,
        brief: Any,
        config: LongMemEvalMethodConfig,
        pool: CandidatePool,
        selector_model: Any,
    ) -> tuple[tuple[MemoryBundle, ...], dict[str, Any], list[str]]:
        d5 = self.artifacts.latest_online(task.task_id, "D5")
        if d5 is None:
            raise ValueError("D6 requires a completed or cached D5 task result")
        if d5.get("budget_signature") != self._budget_signature(config):
            raise ValueError("D5 and D6 configured selector budgets differ")
        target = int(d5["selector_call_count"])
        upper = config.selection.max_model_calls + config.selection.max_parse_retries + 1
        if target > upper:
            raise ValueError("D5 actual selector calls exceed the shared upper budget")
        remaining = target - brief.model_call_count
        if remaining < 0:
            raise RuntimeError("D6 task-brief calls already exceed D5 actual calls")

        if remaining:
            control_config = replace(
                config.selection,
                mode="call_budget_control",
                max_model_calls=remaining,
            )
            selection = self._controller(control_config, selector_model).run(
                brief.task_brief, pool
            )
            selected = selection.selected_bundles
            used = selection.model_call_count
            trace = selection.to_dict()
        else:
            similarity_config = replace(
                config.selection,
                mode="similarity_topk",
                max_model_calls=1,
            )
            selection = self._controller(similarity_config, selector_model).run(
                brief.task_brief, pool
            )
            selected = selection.selected_bundles
            used = 0
            trace = selection.to_dict()

        padding = remaining - used
        if padding < 0:
            raise RuntimeError("D6 exceeded the D5 actual call target")
        if padding and not pool.candidates:
            raise ValueError("D6 cannot run relevance controls without candidates")
        raw_rechecks: list[str] = []
        candidates = cycle(pool.candidates)
        for _ in range(padding):
            candidate = next(candidates)
            raw_rechecks.append(
                selector_model.chat_markdown(
                    [
                        {
                            "role": "system",
                            "content": (
                                "你是额外相关性复核器，只复核候选与任务是否相关，"
                                "不得回答问题，只输出自然语言 Markdown。"
                            ),
                        },
                        {
                            "role": "user",
                            "content": (
                                f"# 任务简报\n\n{render_task_brief(brief.task_brief)}\n\n"
                                f"# 待复核候选\n\n{render_memory_card(candidate)}\n\n"
                                "# 输出格式\n\n相关性：相关或不相关\n理由：一句话"
                            ),
                        },
                    ],
                    temperature=config.selection.selector_temperature,
                )
            )
        trace.update(
            {
                "model_call_count": used,
                "d5_actual_selector_calls": target,
                "shared_upper_selector_calls": upper,
                "d6_core_selector_calls": used,
                "d6_extra_relevance_calls": padding,
            }
        )
        return selected, trace, raw_rechecks

    def _config_hash(self, config: LongMemEvalMethodConfig) -> str:
        payload = {
            "config": config.to_dict(),
            "prompt_versions": PROMPT_VERSIONS,
            "token_counter_version": TOKEN_COUNTER_VERSION,
            "run_metadata": self.run_metadata,
        }
        return hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()

    @staticmethod
    def _budget_signature(config: LongMemEvalMethodConfig) -> dict[str, Any]:
        selection = config.selection
        return {
            "max_candidates": selection.max_candidates,
            "max_selected_items": selection.max_selected_items,
            "max_selected_tokens": selection.max_selected_tokens,
            "max_model_calls": selection.max_model_calls,
            "max_parse_retries": selection.max_parse_retries,
            "selector_temperature": selection.selector_temperature,
            "token_counter_version": TOKEN_COUNTER_VERSION,
        }

    @staticmethod
    def _input_hash(
        task: OnlineTask,
        pool: CandidatePool | None,
        fullturn: Mapping[str, Any] | None,
    ) -> str:
        payload = {
            "online_task": asdict(task),
            "candidate_pool": None if pool is None else pool.to_dict(),
            "frozen_fullturn": fullturn,
        }
        return hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()

    @staticmethod
    def _manifest_hash(manifest: Mapping[str, Any]) -> str:
        return hashlib.sha256(
            json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
