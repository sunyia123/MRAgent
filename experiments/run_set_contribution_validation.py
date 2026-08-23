from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from experience_control.audit import derive_delete_label, pair_is_complementary
from experience_control.core.models import (
    CandidatePool,
    MemoryBundle,
    OnlineTask,
    ReaderResult,
)
from experience_control.evaluation import (
    JudgeRunner,
    RoleTrackedMarkdownModel,
    UsageRecorder,
    answer_f1,
)
from experience_control.feedback.set_contribution_reviewer import (
    PROMPT_VERSION as REVIEW_PROMPT_VERSION,
    SetContributionReview,
    SetContributionReviewer,
)
from experience_control.reader import ContentCachedReader
from experience_control.storage import CachedMarkdownModel
from experiments.run_longmemeval_nested import ExplicitModel, _configure_siliconflow
from experiments.run_longmemeval_set_selection import (
    FORMAL_PROTOCOL,
    SetSelectionExperimentConfig,
    build_set_task,
    output_root_for,
)
from experiments.scientific_common import (
    MODEL_ID,
    ROOT,
    TEMPERATURE,
    append_jsonl,
    canonical_hash,
    git_commit,
    jsonl_rows,
    load_manifest,
    scientific_input_root,
    to_online_task,
)


AUDIT_SEED = 20260822
AUDIT_COUNT = 120
AUDIT_MANIFEST = ROOT / "manifests" / "longmemeval_set_contribution_120.json"
REPORT_PATH = ROOT / "reports" / "LongMemEval_集合贡献验证.md"
PROTOCOL = "longmemeval-set-contribution-validation-v1"
EVIDENCE_REGISTRY = {
    "set_contribution_reviewer": {
        "evidence_id": "集合贡献复盘事前判断",
        "paper_target": "LongMemEval集合贡献验证-三分类与关系表",
    },
    "intervention_reader": {
        "evidence_id": "删除添加组合受控重放",
        "paper_target": "LongMemEval集合贡献验证-干预结果表",
    },
    "judge": {
        "evidence_id": "受控重放固定Judge",
        "paper_target": "LongMemEval集合贡献验证-一致性与关系表",
    },
}


def _rank(task_id: str) -> tuple[bytes, str]:
    value = f"{AUDIT_SEED}:set-contribution:{task_id}".encode("utf-8")
    return hashlib.sha256(value).digest(), task_id


def freeze_audit_manifest(
    *,
    test_manifest: Mapping[str, Any],
    evaluation: Mapping[str, Mapping[str, Any]],
    output_path: Path = AUDIT_MANIFEST,
) -> Path:
    if (
        test_manifest.get("dataset") != "LongMemEval"
        or test_manifest.get("split") != "main_test"
        or test_manifest.get("status") != "frozen_unseen"
        or test_manifest.get("freeze_boundary", {}).get("unseen_main_test") is not True
    ):
        raise ValueError("contribution validation requires the frozen unseen test manifest")
    ids = [str(value) for value in test_manifest["ids"]]
    if set(evaluation) != set(ids):
        raise ValueError("evaluation labels do not exactly cover the unseen test manifest")
    grouped: dict[str, list[str]] = {}
    for task_id in ids:
        grouped.setdefault(
            str(evaluation[task_id].get("question_type", "unknown")), []
        ).append(task_id)
    exact_quotas = {
        group: AUDIT_COUNT * len(values) / len(ids)
        for group, values in grouped.items()
    }
    quotas = {group: int(value) for group, value in exact_quotas.items()}
    remaining = AUDIT_COUNT - sum(quotas.values())
    for group in sorted(
        grouped,
        key=lambda value: (-(exact_quotas[value] - quotas[value]), value),
    )[:remaining]:
        quotas[group] += 1
    selected = {
        task_id
        for group, values in grouped.items()
        for task_id in sorted(values, key=_rank)[: quotas[group]]
    }
    ordered = [task_id for task_id in ids if task_id in selected]
    if len(ordered) != AUDIT_COUNT:
        raise RuntimeError("stratified contribution manifest must contain 120 tasks")
    value = {
        "manifest_version": 1,
        "dataset": "LongMemEval",
        "split": "main_test_contribution_validation",
        "status": "frozen_before_intervention_results",
        "source_manifest": "longmemeval_test_440.json",
        "selection": {
            "seed": AUDIT_SEED,
            "rule": "stratified by official question_type, deterministic SHA-256 rank",
            "quotas": quotas,
            "output_order": "source test manifest order",
        },
        "freeze_boundary": {
            "unseen_main_test": True,
            "intervention_results_unavailable_at_freeze": True,
        },
        "count": len(ordered),
        "ids": ordered,
    }
    payload = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    if output_path.exists() and output_path.read_text(encoding="utf-8") != payload:
        raise FileExistsError(f"refusing to overwrite audit manifest: {output_path}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(payload, encoding="utf-8", newline="\n")
    return output_path


def load_audit_manifest(path: Path = AUDIT_MANIFEST) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if (
        value.get("dataset") != "LongMemEval"
        or value.get("split") != "main_test_contribution_validation"
        or value.get("status") != "frozen_before_intervention_results"
        or value.get("count") != AUDIT_COUNT
        or len(value.get("ids", ())) != AUDIT_COUNT
    ):
        raise ValueError("invalid frozen set-contribution manifest")
    return value


@dataclass(frozen=True)
class ContributionValidationConfig:
    model_id: str = MODEL_ID
    temperature: float = TEMPERATURE
    max_parse_retries: int = 2
    review_prompt_version: str = REVIEW_PROMPT_VERSION
    reader_prompt_version: str = "fixed-reader-v1"
    judge_prompt_version: str = "judge-markdown-v1"
    pair_negative_controls_per_task: int = 1

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _reader_result(value: Mapping[str, Any]) -> ReaderResult:
    return ReaderResult(
        answer=str(value["answer"]),
        cited_memory_ids=tuple(value.get("cited_memory_ids", ())),
        rationale=str(value.get("rationale", "")),
        raw_response=str(value.get("raw_response", "")),
    )


def _active_key(memory_ids: Sequence[str]) -> str:
    return "+".join(sorted(memory_ids)) or "empty"


def _relations(row: Mapping[str, Any], review: Mapping[str, Any]) -> list[dict[str, str]]:
    claims = []
    for method in ("L4", "L5"):
        trace = row["methods"][method]["selection_trace"]
        source = trace.get("relations", ())
        for relation in source:
            right = relation.get("right_memory_id")
            if right:
                claims.append(
                    {
                        "left": str(relation["left_memory_id"]),
                        "right": str(right),
                        "type": str(relation["relation_type"]),
                        "source": method,
                    }
                )
    for relation in review.get("relations", ()):
        target = relation.get("target")
        if target and target != "task_scope":
            claims.append(
                {
                    "left": str(relation["source_memory_id"]),
                    "right": str(target),
                    "type": str(relation["relation_type"]),
                    "source": "reviewer",
                }
            )
    unique = {}
    for claim in claims:
        key = (claim["left"], claim["right"], claim["type"], claim["source"])
        unique[key] = claim
    return list(unique.values())


def build_intervention_plan(
    row: Mapping[str, Any], review: Mapping[str, Any]
) -> tuple[dict[str, Any], ...]:
    pool = CandidatePool.from_dict(row["candidate_pool"])
    candidate_ids = [bundle.memory_id for bundle in pool.candidates]
    selected = list(row["methods"]["L5"]["selected_memory_ids"])
    plans = [
        {
            "condition": "full",
            "active_memory_ids": selected,
            "evidence_role": "deletion_baseline",
        }
    ]
    plans.extend(
        {
            "condition": f"delete:{memory_id}",
            "active_memory_ids": [value for value in selected if value != memory_id],
            "evidence_role": "delete_selected_memory",
            "target_memory_id": memory_id,
        }
        for memory_id in selected
    )
    claims = _relations(row, review)
    related_unselected = []
    for claim in claims:
        for memory_id in (claim["left"], claim["right"]):
            if memory_id in candidate_ids and memory_id not in selected:
                related_unselected.append(memory_id)
    excluded = [memory_id for memory_id in candidate_ids if memory_id not in selected]
    addition = next(iter(dict.fromkeys(related_unselected + excluded)), None)
    if addition:
        plans.append(
            {
                "condition": f"add:{addition}",
                "active_memory_ids": selected + [addition],
                "evidence_role": "add_excluded_candidate",
                "target_memory_id": addition,
            }
        )

    declared_pairs = []
    for claim in claims:
        pair = tuple(sorted((claim["left"], claim["right"])))
        if all(memory_id in candidate_ids for memory_id in pair):
            declared_pairs.append((pair, claim))
    if declared_pairs:
        pair, claim = declared_pairs[0]
        for active, suffix in (((pair[0],), "A"), ((pair[1],), "B"), (pair, "A+B")):
            plans.append(
                {
                    "condition": f"pair:{pair[0]}+{pair[1]}:{suffix}",
                    "active_memory_ids": list(active),
                    "evidence_role": "declared_relation_replay",
                    "relation_claim": claim,
                }
            )
    negative_candidates = [value for value in excluded if value != addition]
    if len(negative_candidates) >= 2:
        pair = tuple(negative_candidates[:2])
        for active, suffix in (((pair[0],), "A"), ((pair[1],), "B"), (pair, "A+B")):
            plans.append(
                {
                    "condition": f"negative-pair:{pair[0]}+{pair[1]}:{suffix}",
                    "active_memory_ids": list(active),
                    "evidence_role": "stratified_negative_relation_control",
                    "relation_claim": None,
                }
            )
    unique = {}
    for plan in plans:
        unique[(plan["condition"], tuple(plan["active_memory_ids"]))] = plan
    return tuple(unique.values())


ModelFactory = Callable[[str, str], Any]


class SetContributionValidationRunner:
    def __init__(
        self,
        *,
        commit: str,
        formal_rows: Sequence[Mapping[str, Any]],
        audit_manifest: Mapping[str, Any],
        online_tasks: Mapping[str, OnlineTask],
        evaluation: Mapping[str, Mapping[str, Any]],
        output_root: Path,
        model_factory: ModelFactory,
        config: ContributionValidationConfig | None = None,
        report_path: Path | None = REPORT_PATH,
    ):
        self.commit = commit
        self.rows = {str(row["task_id"]): dict(row) for row in formal_rows}
        self.audit_manifest = dict(audit_manifest)
        self.online_tasks = dict(online_tasks)
        self.evaluation = dict(evaluation)
        self.output_root = Path(output_root)
        self.model_factory = model_factory
        self.config = config or ContributionValidationConfig()
        self.report_path = report_path
        ids = tuple(self.audit_manifest["ids"])
        if not set(ids).issubset(self.rows) or not set(ids).issubset(self.online_tasks):
            raise ValueError("formal results and online tasks must cover the audit manifest")
        if any(
            self.rows[task_id].get("git_commit") != commit
            or self.rows[task_id].get("protocol") != FORMAL_PROTOCOL
            for task_id in ids
        ):
            raise ValueError("audit inputs must be complete formal set-selection results")
        self.usage = UsageRecorder(self.output_root / "usage.jsonl")
        self.config_payload = {
            "protocol": PROTOCOL,
            "git_commit": commit,
            "manifest_hash": canonical_hash(self.audit_manifest),
            "config": self.config.to_dict(),
            "evidence_registry": EVIDENCE_REGISTRY,
        }
        self.config_hash = canonical_hash(self.config_payload)

    def _model(self, task_id: str, role: str, prompt_version: str):
        tracked = RoleTrackedMarkdownModel(
            self.model_factory(task_id, role),
            task_id=task_id,
            role=role,
            usage_recorder=self.usage,
        )
        return CachedMarkdownModel(
            tracked,
            self.output_root / "cache" / "markdown_calls.jsonl",
            model_id=self.config.model_id,
            prompt_version=prompt_version,
        )

    def _reader(self, task_id: str) -> ContentCachedReader:
        return ContentCachedReader(
            self._model(task_id, "intervention_reader", "fixed-reader-v1"),
            self.output_root / "cache" / "reader_results.jsonl",
            model_id=self.config.model_id,
            temperature=self.config.temperature,
            max_retries=self.config.max_parse_retries,
        )

    def _judge(self, task_id: str) -> JudgeRunner:
        return JudgeRunner(
            self.model_factory(task_id, "intervention_judge"),
            self.output_root / "cache" / "judge_results.jsonl",
            usage_recorder=self.usage,
            temperature=self.config.temperature,
            max_parse_retries=self.config.max_parse_retries,
            judge_id=f"{self.config.model_id}:fixed-markdown-judge",
        )

    def run_reviews(self) -> int:
        path = self.output_root / "reviews.jsonl"
        existing = {str(row["task_id"]): row for row in jsonl_rows(path)}
        completed = 0
        for task_id in self.audit_manifest["ids"]:
            if task_id in existing:
                if existing[task_id].get("config_hash") != self.config_hash:
                    raise ValueError("review cache mixes configurations")
                continue
            formal = self.rows[task_id]
            task = build_set_task(self.online_tasks[task_id], SetSelectionExperimentConfig())
            pool = CandidatePool.from_dict(formal["candidate_pool"])
            selected_ids = formal["methods"]["L5"]["selected_memory_ids"]
            by_id = {bundle.memory_id: bundle for bundle in pool.candidates}
            bundles = tuple(by_id[memory_id] for memory_id in selected_ids)
            if bundles:
                review = SetContributionReviewer(
                    self._model(task_id, "set_contribution_reviewer", REVIEW_PROMPT_VERSION),
                    temperature=self.config.temperature,
                    max_parse_retries=self.config.max_parse_retries,
                ).review(
                    task,
                    bundles,
                    _reader_result(formal["methods"]["L5"]["reader"]),
                    result_correct=bool(formal["methods"]["L5"]["judge"]["correct"]),
                )
            else:
                review = SetContributionReview((), (), "", ())
            append_jsonl(
                path,
                {
                    "status": "review_complete_before_interventions",
                    "task_id": task_id,
                    "git_commit": self.commit,
                    "config_hash": self.config_hash,
                    "review": review.to_dict(),
                    "formal_l5_result_hash": canonical_hash(
                        formal["methods"]["L5"]
                    ),
                },
            )
            completed += 1
        return completed

    def _require_all_reviews(self) -> dict[str, dict[str, Any]]:
        rows = jsonl_rows(self.output_root / "reviews.jsonl")
        by_id = {str(row["task_id"]): row for row in rows}
        if set(by_id) != set(self.audit_manifest["ids"]):
            raise RuntimeError("all reviewer outputs must freeze before interventions")
        return by_id

    def run_interventions(self) -> int:
        reviews = self._require_all_reviews()
        path = self.output_root / "interventions.jsonl"
        existing = {
            (str(row["task_id"]), str(row["condition"])): row
            for row in jsonl_rows(path)
        }
        completed = 0
        for task_id in self.audit_manifest["ids"]:
            formal = self.rows[task_id]
            pool = CandidatePool.from_dict(formal["candidate_pool"])
            by_id = {bundle.memory_id: bundle for bundle in pool.candidates}
            task = build_set_task(self.online_tasks[task_id], SetSelectionExperimentConfig())
            label = self.evaluation[task_id]
            plans = build_intervention_plan(formal, reviews[task_id]["review"])
            for plan in plans:
                key = (task_id, str(plan["condition"]))
                if key in existing:
                    if existing[key].get("config_hash") != self.config_hash:
                        raise ValueError("intervention cache mixes configurations")
                    continue
                if plan["condition"] == "full":
                    reader_value = formal["methods"]["L5"]["reader"]
                    judge_value = formal["methods"]["L5"]["judge"]
                    answer = str(reader_value["answer"])
                    correct = bool(judge_value["correct"])
                    cache_replay = True
                else:
                    bundles = tuple(
                        by_id[memory_id] for memory_id in plan["active_memory_ids"]
                    )
                    reader = self._reader(task_id).answer(task, bundles)
                    judged = self._judge(task_id).evaluate_offline(
                        task_id=f"{task_id}:{plan['condition']}",
                        question=task.raw_question,
                        reference_answer=str(label["answer"]),
                        predicted_answer=reader.result.answer,
                    )
                    reader_value = {
                        **asdict(reader.result),
                        "cache_key": reader.cache_key,
                        "cached": reader.cached,
                    }
                    judge_value = asdict(judged)
                    answer = reader.result.answer
                    correct = judged.correct
                    cache_replay = False
                row = {
                    "status": "complete",
                    "task_id": task_id,
                    "condition": plan["condition"],
                    "git_commit": self.commit,
                    "config_hash": self.config_hash,
                    "evidence_role": plan["evidence_role"],
                    "paper_target": "LongMemEval集合贡献验证",
                    "active_memory_ids": list(plan["active_memory_ids"]),
                    "target_memory_id": plan.get("target_memory_id"),
                    "relation_claim": plan.get("relation_claim"),
                    "reader": reader_value,
                    "judge": judge_value,
                    "answer_f1": answer_f1(answer, str(label["answer"])),
                    "judge_correct": correct,
                    "cache_replay": cache_replay,
                }
                append_jsonl(path, row)
                existing[key] = row
                completed += 1
            if self.report_path is not None:
                write_report(self.output_root, self.report_path)
        return completed

    def run(self) -> tuple[int, int]:
        reviews = self.run_reviews()
        interventions = self.run_interventions()
        return reviews, interventions


def _classification_metrics(pairs: Sequence[tuple[str, str]]) -> dict[str, Any]:
    labels = ("有帮助", "无明显作用", "造成误导")
    confusion = {
        predicted: {derived: 0 for derived in labels} for predicted in labels
    }
    for predicted, derived in pairs:
        confusion[predicted][derived] += 1
    recalls = []
    f1s = []
    for label in labels:
        true_positive = confusion[label][label]
        predicted_count = sum(confusion[label].values())
        derived_count = sum(confusion[value][label] for value in labels)
        precision = true_positive / predicted_count if predicted_count else 0.0
        recall = true_positive / derived_count if derived_count else 0.0
        recalls.append(recall)
        f1s.append(
            0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)
        )
    return {
        "count": len(pairs),
        "macro_f1": sum(f1s) / len(f1s),
        "balanced_accuracy": sum(recalls) / len(recalls),
        "confusion": confusion,
    }


def write_report(output_root: Path, report_path: Path = REPORT_PATH) -> Path:
    review_rows = {row["task_id"]: row for row in jsonl_rows(output_root / "reviews.jsonl")}
    intervention_rows = jsonl_rows(output_root / "interventions.jsonl")
    by_task: dict[str, dict[str, Mapping[str, Any]]] = {}
    for row in intervention_rows:
        by_task.setdefault(str(row["task_id"]), {})[str(row["condition"])] = row
    pairs = []
    deletion_changes = Counter()
    for task_id, conditions in by_task.items():
        full = conditions.get("full")
        review = review_rows.get(task_id)
        if full is None or review is None:
            continue
        predicted = {
            item["memory_id"]: item["label"] for item in review["review"]["items"]
        }
        for memory_id, label in predicted.items():
            deleted = conditions.get(f"delete:{memory_id}")
            if deleted is None:
                continue
            derived = derive_delete_label(
                float(full["judge_correct"]), float(deleted["judge_correct"])
            )
            pairs.append((label, derived))
            deletion_changes[derived] += 1
    metrics = _classification_metrics(pairs) if pairs else None

    declared_pair_results = []
    for conditions in by_task.values():
        groups: dict[str, dict[str, Mapping[str, Any]]] = {}
        for name, row in conditions.items():
            if not name.startswith(("pair:", "negative-pair:")):
                continue
            prefix, suffix = name.rsplit(":", 1)
            groups.setdefault(prefix, {})[suffix] = row
        for prefix, values in groups.items():
            if set(values) != {"A", "B", "A+B"}:
                continue
            derived = pair_is_complementary(
                float(values["A"]["answer_f1"]),
                float(values["B"]["answer_f1"]),
                float(values["A+B"]["answer_f1"]),
            )
            declared_pair_results.append((prefix.startswith("pair:"), derived))
    true_positive = sum(predicted and derived for predicted, derived in declared_pair_results)
    predicted_positive = sum(predicted for predicted, _ in declared_pair_results)
    actual_positive = sum(derived for _, derived in declared_pair_results)
    pair_precision = (
        true_positive / predicted_positive if predicted_positive else None
    )
    pair_recall = true_positive / actual_positive if actual_positive else None

    lines = [
        "# LongMemEval 集合贡献验证",
        "",
        "研究问题：集合贡献复盘的逐经验标签和关系声明是否得到删除、添加与组合重放支持。",
        "",
        f"Reviewer 已冻结：{len(review_rows)}/120  ",
        f"已完成重放条件：{len(intervention_rows)}",
        "",
        "## 三分类复盘与删除重放",
        "",
    ]
    if metrics is None:
        lines.append("尚无完整删除重放结果。")
    else:
        lines.extend(
            [
                f"- 样本数：{metrics['count']}",
                f"- 宏平均 F1：{metrics['macro_f1']:.4f}",
                f"- 平衡准确率：{metrics['balanced_accuracy']:.4f}",
                f"- 删除后下降：{deletion_changes['有帮助']}",
                f"- 删除后不变：{deletion_changes['无明显作用']}",
                f"- 删除后改善：{deletion_changes['造成误导']}",
                "",
                "| Reviewer\\重放 | 有帮助 | 无明显作用 | 造成误导 |",
                "|---|---:|---:|---:|",
                *[
                    "| "
                    + predicted
                    + " | "
                    + " | ".join(
                        str(metrics["confusion"][predicted][derived])
                        for derived in ("有帮助", "无明显作用", "造成误导")
                    )
                    + " |"
                    for predicted in ("有帮助", "无明显作用", "造成误导")
                ],
            ]
        )
    lines.extend(
        [
            "",
            "## 组合关系",
            "",
            f"- 完整候选对：{len(declared_pair_results)}",
            f"- 互补关系精确率：{'—' if pair_precision is None else f'{pair_precision:.4f}'}",
            f"- 互补关系召回率：{'—' if pair_recall is None else f'{pair_recall:.4f}'}",
            "",
            "所有 Reviewer 输出在任何干预结果开放前单独落盘；重放调用逐条绑定删除、添加、声明关系或固定负例。",
        ]
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return report_path


def _real_model_factory(task_id: str, role: str):
    from llm.controller import LLM

    return ExplicitModel(LLM(), MODEL_ID)


def run_cli() -> tuple[int, int]:
    _configure_siliconflow()
    commit = git_commit(require_clean=True)
    test_manifest, _, output_name = load_manifest("main_test")
    audit_manifest = load_audit_manifest()
    input_root = scientific_input_root(test_manifest, "main_test")
    online_values = json.loads((input_root / "online.json").read_text(encoding="utf-8"))
    evaluation = json.loads((input_root / "evaluation.json").read_text(encoding="utf-8"))
    online_tasks = {
        str(value["task_id"]): to_online_task(value) for value in online_values
    }
    formal_root = output_root_for(commit, output_name)
    rows = jsonl_rows(formal_root / "results.jsonl")
    if len(rows) != 440:
        raise RuntimeError("set contribution validation requires complete test440")
    output_root = (
        ROOT
        / "runs"
        / "scientific"
        / "longmemeval_set_contribution"
        / commit
        / "test120"
    )
    return SetContributionValidationRunner(
        commit=commit,
        formal_rows=rows,
        audit_manifest=audit_manifest,
        online_tasks=online_tasks,
        evaluation=evaluation,
        output_root=output_root,
        model_factory=_real_model_factory,
    ).run()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze-manifest", action="store_true")
    args = parser.parse_args()
    if args.freeze_manifest:
        manifest, _, _ = load_manifest("main_test")
        input_root = scientific_input_root(manifest, "main_test")
        evaluation = json.loads(
            (input_root / "evaluation.json").read_text(encoding="utf-8")
        )
        freeze_audit_manifest(test_manifest=manifest, evaluation=evaluation)
        return
    run_cli()


if __name__ == "__main__":
    main()
