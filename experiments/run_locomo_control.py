from __future__ import annotations

import hashlib
import json
import random
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Mapping, Sequence

from experience_control.core.models import (
    CandidatePool,
    MemoryBundle,
    MemoryRelation,
    OnlineTask,
    ReaderResult,
    TaskBrief,
)
from experience_control.evaluation import compute_task_metrics
from experience_control.evaluation.judge_runner import JudgeResult
from experience_control.feedback.contribution_reviewer import (
    ContributionItem,
    ContributionReview,
)
from experience_control.feedback.leakage_sanitizer import LeakageSanitizer
from experience_control.feedback.reflection_writer import ReflectionUpdate
from experience_control.feedback.update_policy import FeedbackUpdatePolicy
from experience_control.storage.sidecar_store import SidecarStore


METHODS = ("E0", "E1", "E2", "E3", "E4", "E5", "E6")
WRITEBACK_METHODS = {"E2", "E3", "E4", "E6"}
EXPECTED_CONVERSATIONS = ("conv-26", "conv-30")
FORBIDDEN_ONLINE_KEYS = {
    "answer",
    "reference_answer",
    "evidence",
    "official_evidence",
    "question_type",
    "category",
    "judge",
    "gold",
}


@dataclass(frozen=True)
class ControlSelection:
    task_brief: TaskBrief
    selected_bundles: tuple[MemoryBundle, ...]
    raw_trace: Mapping[str, object]


@dataclass(frozen=True)
class LocomoRuntime:
    upstream_answer: Callable[[OnlineTask], ReaderResult] | None
    build_candidate_pool: Callable[[OnlineTask, SidecarStore], CandidatePool] | None
    select: Callable[[OnlineTask, CandidatePool], ControlSelection] | None
    read: Callable[[TaskBrief, Sequence[MemoryBundle]], ReaderResult] | None
    judge: Callable[[str, str, str, str], JudgeResult]
    review: Callable[
        [TaskBrief, Sequence[MemoryBundle], ReaderResult, bool], ContributionReview
    ] | None = None
    reflect: Callable[
        [TaskBrief, MemoryBundle, ContributionItem, bool], ReflectionUpdate
    ] | None = None


RuntimeFactory = Callable[[str, str, SidecarStore, Path], LocomoRuntime]
QuestionLoader = Callable[[str], Sequence[OnlineTask]]
EvalLabelLoader = Callable[[str, str], Mapping[str, object]]


def load_frozen_development_manifest(path: str | Path) -> dict:
    manifest = json.loads(Path(path).read_text(encoding="utf-8"))
    boundary = manifest.get("freeze_boundary", {})
    if (
        manifest.get("dataset") != "LoCoMo"
        or manifest.get("split") != "development"
        or manifest.get("status") != "frozen"
        or boundary.get("development_only") is not True
        or tuple(manifest.get("ids", ())) != EXPECTED_CONVERSATIONS
    ):
        raise ValueError(
            "LoCoMo control requires the frozen development manifest for "
            "conv-26 and conv-30"
        )
    return manifest


def _config_hash(
    prompt_versions: Mapping[str, str],
    question_order: Mapping[str, Sequence[str]],
    experiment_config: Mapping[str, object],
    random_seed: int,
) -> str:
    payload = {
        "methods": METHODS,
        "prompt_versions": dict(sorted(prompt_versions.items())),
        "question_order": {
            key: list(value) for key, value in sorted(question_order.items())
        },
        "experiment_config": experiment_config,
        "random_seed": random_seed,
    }
    canonical = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _append_jsonl(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as output:
        output.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        output.flush()


def _read_jsonl(path: Path) -> tuple[dict, ...]:
    if not path.exists():
        return ()
    return tuple(
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    )


def _assert_online_only(value: object) -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            normalized_key = str(key).casefold().replace("-", "_")
            if normalized_key in FORBIDDEN_ONLINE_KEYS or any(
                token in normalized_key
                for token in ("answer", "evidence", "judge", "gold")
            ):
                raise ValueError(f"forbidden online field: {key}")
            _assert_online_only(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _assert_online_only(item)


def _task_brief(online_task: OnlineTask) -> TaskBrief:
    return TaskBrief(
        task_id=online_task.task_id,
        objective=online_task.question,
        known_information=(),
        unresolved_requirements=(),
        exclusions=(),
        temporal_anchor=online_task.temporal_anchor,
        raw_question=online_task.question,
    )


def _review_to_dict(review: ContributionItem) -> dict:
    return asdict(review)


def _update_to_dict(update: ReflectionUpdate) -> dict:
    return {
        "memory_id": update.memory_id,
        "usage_note": update.usage_note,
        "priority_delta": update.priority_delta,
        "relations": [asdict(relation) for relation in update.relations],
        "raw_response": update.raw_response,
    }


def _review_from_dict(value: Mapping[str, object]) -> ContributionItem:
    return ContributionItem(
        memory_id=str(value["memory_id"]),
        label=str(value["label"]),
        evidence=str(value["evidence"]),
        usage_guidance=str(value["usage_guidance"]),
    )


def _update_from_dict(value: Mapping[str, object]) -> ReflectionUpdate:
    return ReflectionUpdate(
        memory_id=str(value["memory_id"]),
        usage_note=str(value["usage_note"]),
        priority_delta=int(value["priority_delta"]),
        relations=tuple(
            MemoryRelation(**relation) for relation in value.get("relations", ())
        ),
        raw_response=str(value.get("raw_response", "")),
    )


class LocomoControlRunner:
    def __init__(
        self,
        *,
        manifest_path: str | Path,
        output_root: str | Path,
        question_loader: QuestionLoader,
        eval_label_loader: EvalLabelLoader,
        runtime_factory: RuntimeFactory,
        question_order: Mapping[str, Sequence[str]],
        prompt_versions: Mapping[str, str],
        experiment_config: Mapping[str, object],
        random_seed: int = 20260822,
    ):
        self.manifest = load_frozen_development_manifest(manifest_path)
        self.output_root = Path(output_root)
        self.question_loader = question_loader
        self.eval_label_loader = eval_label_loader
        self.runtime_factory = runtime_factory
        self.question_order = {
            key: tuple(value) for key, value in question_order.items()
        }
        missing_order = set(EXPECTED_CONVERSATIONS) - set(self.question_order)
        extra_order = set(self.question_order) - set(EXPECTED_CONVERSATIONS)
        if missing_order or extra_order:
            raise ValueError(
                "question order must cover exactly the frozen conversations; "
                f"missing={sorted(missing_order)}, extra={sorted(extra_order)}"
            )
        if not prompt_versions or any(not value for value in prompt_versions.values()):
            raise ValueError("prompt versions must be non-empty")
        self.prompt_versions = dict(prompt_versions)
        if not experiment_config:
            raise ValueError("experiment config must be non-empty")
        self.experiment_config = dict(experiment_config)
        self.random_seed = random_seed
        self.config_hash = _config_hash(
            self.prompt_versions,
            self.question_order,
            self.experiment_config,
            self.random_seed,
        )

    def _validate_scope(self, method: str, conversation_id: str) -> None:
        if method not in METHODS:
            raise ValueError(f"unsupported method: {method}")
        if conversation_id not in self.manifest["ids"]:
            raise ValueError("conversation is outside the frozen development manifest")

    def _paths(self, method: str, conversation_id: str) -> tuple[Path, Path, Path]:
        scope = self.output_root / method / conversation_id
        return scope / "sidecar", scope / "usage.jsonl", scope / "raw.jsonl"

    def _load_questions(self, conversation_id: str) -> tuple[OnlineTask, ...]:
        questions = tuple(self.question_loader(conversation_id))
        observed = tuple(question.task_id for question in questions)
        expected = self.question_order[conversation_id]
        if observed != expected:
            raise ValueError(
                f"question order differs from frozen order: {observed} != {expected}"
            )
        if any(
            question.conversation_id != conversation_id
            for question in questions
        ):
            raise ValueError("question belongs to a different conversation")
        for question in questions:
            if not isinstance(question, OnlineTask):
                raise TypeError("question_loader must return OnlineTask objects")
            _assert_online_only(asdict(question))
        return questions

    def _eval_label(self, conversation_id: str, task_id: str) -> Mapping[str, object]:
        label = self.eval_label_loader(conversation_id, task_id)
        if not isinstance(label, Mapping) or not isinstance(label.get("answer"), str):
            raise ValueError("eval label must contain a string answer")
        return label

    def _cached_rows(self, raw_path: Path, method: str, conversation_id: str) -> dict:
        latest = {}
        for row in _read_jsonl(raw_path):
            if (
                row.get("method") != method
                or row.get("conversation_id") != conversation_id
                or row.get("config_hash") != self.config_hash
            ):
                raise ValueError("cached row belongs to a different frozen run")
            latest[row["task_id"]] = row
        return latest

    @staticmethod
    def _require_runtime(method: str, runtime: LocomoRuntime) -> None:
        if method == "E0":
            if runtime.upstream_answer is None:
                raise ValueError("E0 requires upstream_answer")
            return
        if any(
            component is None
            for component in (
                runtime.build_candidate_pool,
                runtime.select,
                runtime.read,
            )
        ):
            raise ValueError(f"{method} requires pool, selection, and Reader components")
        if method in {"E3", "E4", "E5", "E6"} and runtime.review is None:
            raise ValueError(f"{method} requires ContributionReviewer")
        if method in {"E4", "E5", "E6"} and runtime.reflect is None:
            raise ValueError(f"{method} requires ReflectionWriter")

    def _execute_task(
        self,
        method: str,
        online: OnlineTask,
        sidecar: SidecarStore,
        runtime: LocomoRuntime,
    ) -> tuple[TaskBrief, tuple[MemoryBundle, ...], ReaderResult, dict]:
        if method == "E0":
            task = _task_brief(online)
            bundles: tuple[MemoryBundle, ...] = ()
            assert runtime.upstream_answer is not None
            reader_result = runtime.upstream_answer(online)
            selection_trace: dict = {"mode": "upstream", "selected_memory_ids": []}
        else:
            assert runtime.build_candidate_pool is not None
            assert runtime.select is not None
            assert runtime.read is not None
            pool = runtime.build_candidate_pool(online, sidecar)
            if pool.task_id != online.task_id:
                raise ValueError("candidate pool belongs to a different task")
            selection = runtime.select(online, pool)
            if selection.task_brief.task_id != online.task_id:
                raise ValueError("selection belongs to a different task")
            task = selection.task_brief
            bundles = selection.selected_bundles
            reader_result = runtime.read(task, bundles)
            selection_trace = dict(selection.raw_trace)
        return task, bundles, reader_result, selection_trace

    @staticmethod
    def _metrics(
        run_task_id: str,
        bundles: Sequence[MemoryBundle],
        reader_result: ReaderResult,
        judge_result: JudgeResult,
        label: Mapping[str, object],
    ) -> dict:
        predicted_turn_ids = {
            turn_id for bundle in bundles for turn_id in bundle.source_turn_ids
        }
        predicted_session_ids = {
            session_id
            for bundle in bundles
            for session_id in bundle.source_session_ids
        }
        reference_turn_ids = {
            str(turn_id) for turn_id in label.get("evidence", ())
        }
        reference_session_ids = {
            turn_id.split(":", 1)[0] for turn_id in reference_turn_ids
        }
        result = asdict(
            compute_task_metrics(
                task_id=run_task_id,
                predicted_answer=reader_result.answer,
                reference_answer=str(label["answer"]),
                judge_result=judge_result,
                predicted_session_ids=predicted_session_ids,
                reference_session_ids=reference_session_ids,
                predicted_turn_ids=predicted_turn_ids,
                reference_turn_ids=reference_turn_ids,
            )
        )
        result.pop("task_id")
        return result

    def _feedback_plan(
        self,
        method: str,
        conversation_id: str,
        task: TaskBrief,
        bundles: tuple[MemoryBundle, ...],
        reader_result: ReaderResult,
        judge_result: JudgeResult,
        runtime: LocomoRuntime,
    ) -> list[dict]:
        if method in {"E0", "E1"} or not bundles:
            return []
        if method == "E2":
            delta = 1 if judge_result.correct else -1
            return [
                {
                    "target_memory_id": bundle.memory_id,
                    "source_memory_id": bundle.memory_id,
                    "review": _review_to_dict(
                        ContributionItem(
                            bundle.memory_id,
                            "有帮助" if judge_result.correct else "造成误导",
                            "共同任务结果更新。",
                            "仅更新共同优先级。",
                        )
                    ),
                    "update": _update_to_dict(
                        ReflectionUpdate(bundle.memory_id, "", delta, (), "")
                    ),
                }
                for bundle in bundles
            ]

        assert runtime.review is not None
        contribution = runtime.review(
            task, bundles, reader_result, judge_result.correct
        )
        by_id = {bundle.memory_id: bundle for bundle in bundles}
        reviewed_ids = tuple(item.memory_id for item in contribution.items)
        if (
            len(set(reviewed_ids)) != len(reviewed_ids)
            or set(reviewed_ids) != set(by_id)
        ):
            raise ValueError("review must cover each selected memory exactly once")
        if method == "E3":
            deltas = {"有帮助": 1, "无明显作用": 0, "造成误导": -1}
            return [
                {
                    "target_memory_id": item.memory_id,
                    "source_memory_id": item.memory_id,
                    "review": _review_to_dict(item),
                    "update": _update_to_dict(
                        ReflectionUpdate(
                            item.memory_id, "", deltas[item.label], (), ""
                        )
                    ),
                }
                for item in contribution.items
            ]

        assert runtime.reflect is not None
        generated_by_id = {
            item.memory_id: (
                item,
                runtime.reflect(
                    task, by_id[item.memory_id], item, judge_result.correct
                ),
            )
            for item in contribution.items
        }
        if any(
            update.memory_id != memory_id
            for memory_id, (_, update) in generated_by_id.items()
        ):
            raise ValueError("reflection update belongs to a different memory")
        generated = [generated_by_id[bundle.memory_id] for bundle in bundles]
        if method == "E6":
            source_indexes = list(range(len(generated)))
            random.Random(
                f"{self.random_seed}:{conversation_id}:{task.task_id}"
            ).shuffle(source_indexes)
            if len(source_indexes) > 1 and source_indexes == list(range(len(generated))):
                source_indexes = source_indexes[1:] + source_indexes[:1]
            generated = [generated[index] for index in source_indexes]

        plan = []
        for target, (source_review, source_update) in zip(bundles, generated):
            review = ContributionItem(
                target.memory_id,
                source_review.label,
                source_review.evidence,
                source_review.usage_guidance,
            )
            update = ReflectionUpdate(
                target.memory_id,
                source_update.usage_note,
                source_update.priority_delta,
                source_update.relations,
                source_update.raw_response,
            )
            plan.append(
                {
                    "target_memory_id": target.memory_id,
                    "source_memory_id": source_review.memory_id,
                    "review": _review_to_dict(review),
                    "update": _update_to_dict(update),
                }
            )
        return plan

    @staticmethod
    def _apply_feedback_plan(
        method: str,
        task: TaskBrief,
        reference_answer: str,
        predicted_answer: str,
        plan: Sequence[Mapping[str, object]],
        sidecar: SidecarStore,
    ) -> int:
        sanitizer = LeakageSanitizer()
        for item in plan:
            update = _update_from_dict(item["update"])
            sanitizer.validate(
                [update.usage_note, *(relation.note for relation in update.relations)],
                forbidden_texts=(
                    task.raw_question,
                    reference_answer,
                    predicted_answer,
                ),
            )
        if method == "E5":
            return 0

        writes = 0
        for item in plan:
            target_id = str(item["target_memory_id"])
            if sidecar.get(target_id).provenance.get("task_id") == task.task_id:
                continue
            review = _review_from_dict(item["review"])
            update = _update_from_dict(item["update"])
            if method in {"E2", "E3"}:
                sidecar.append(
                    target_id,
                    usage_notes=(),
                    priority_delta=update.priority_delta,
                    provenance={"task_id": task.task_id, "review_label": review.label},
                )
            else:
                FeedbackUpdatePolicy(sidecar, sanitizer).apply(
                    task, review, update, reference_answer=reference_answer
                )
            writes += 1
        return writes

    def run(self, method: str, conversation_id: str) -> tuple[dict, ...]:
        # Scope checks intentionally happen before task or runtime/model loading.
        self._validate_scope(method, conversation_id)
        sidecar_path, usage_path, raw_path = self._paths(method, conversation_id)
        questions = self._load_questions(conversation_id)
        cached = self._cached_rows(raw_path, method, conversation_id)
        unknown_cached = set(cached) - {
            question.task_id for question in questions
        }
        if unknown_cached:
            raise ValueError(f"cached tasks are outside frozen order: {sorted(unknown_cached)}")

        sidecar = SidecarStore(sidecar_path)
        if (
            method not in WRITEBACK_METHODS
            and sidecar.versions_path.exists()
            and sidecar.versions_path.stat().st_size
        ):
            raise ValueError(f"{method} must keep an empty sidecar")
        if not cached and sidecar.versions_path.exists() and sidecar.versions_path.stat().st_size:
            raise ValueError("new method/conversation run requires an empty sidecar")

        runtime: LocomoRuntime | None = None
        completed = []
        for order_index, question in enumerate(questions):
            task_id = question.task_id
            run_task_id = f"{method}:{task_id}"
            row = cached.get(task_id)
            if row is not None and row.get("order_index") != order_index:
                raise ValueError("cached task order differs from frozen question order")
            if row is not None and row.get("stage") == "complete":
                completed.append(row)
                continue

            if row is not None and row.get("stage") == "evaluated":
                task = TaskBrief.from_dict(row["task_brief"])
                label = self._eval_label(conversation_id, task_id)
                writes = self._apply_feedback_plan(
                    method,
                    task,
                    str(label["answer"]),
                    str(row["reader_result"]["answer"]),
                    row["feedback_plan"],
                    sidecar,
                )
                intended_writes = len(row["feedback_plan"]) if method in WRITEBACK_METHODS else 0
                complete_row = {
                    **row,
                    "stage": "complete",
                    "write_count": intended_writes,
                    "applied_now_count": writes,
                }
                _append_jsonl(raw_path, complete_row)
                cached[task_id] = complete_row
                completed.append(complete_row)
                continue

            if runtime is None:
                runtime = self.runtime_factory(
                    method, conversation_id, sidecar, usage_path
                )
                self._require_runtime(method, runtime)
            task, bundles, reader_result, selection_trace = (
                self._execute_task(method, question, sidecar, runtime)
            )
            label = self._eval_label(conversation_id, task_id)
            judge_result = runtime.judge(
                run_task_id,
                question.question,
                str(label["answer"]),
                reader_result.answer,
            )
            if judge_result.task_id != run_task_id:
                raise ValueError("Judge result belongs to a different run task")
            plan = self._feedback_plan(
                method,
                conversation_id,
                task,
                bundles,
                reader_result,
                judge_result,
                runtime,
            )
            evaluated_row = {
                "stage": "evaluated",
                "method": method,
                "conversation_id": conversation_id,
                "task_id": task_id,
                "run_task_id": run_task_id,
                "order_index": order_index,
                "config_hash": self.config_hash,
                "experiment_config": self.experiment_config,
                "prompt_versions": self.prompt_versions,
                "usage_log": str(usage_path),
                "prompt_version": json.dumps(
                    self.prompt_versions, ensure_ascii=False, sort_keys=True
                ),
                "raw_trace_path": str(raw_path.resolve()),
                "task_brief": task.to_dict(),
                "selected_memory_ids": [bundle.memory_id for bundle in bundles],
                "selection_trace": selection_trace,
                "reader_result": asdict(reader_result),
                "judge_result": asdict(judge_result),
                **self._metrics(
                    run_task_id, bundles, reader_result, judge_result, label
                ),
                "feedback_plan": plan,
            }
            _append_jsonl(raw_path, evaluated_row)
            writes = self._apply_feedback_plan(
                method,
                task,
                str(label["answer"]),
                reader_result.answer,
                plan,
                sidecar,
            )
            complete_row = {
                **evaluated_row,
                "stage": "complete",
                "write_count": len(plan) if method in WRITEBACK_METHODS else 0,
                "applied_now_count": writes,
            }
            _append_jsonl(raw_path, complete_row)
            cached[task_id] = complete_row
            completed.append(complete_row)
        return tuple(completed)
