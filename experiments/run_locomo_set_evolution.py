from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import mean
from time import perf_counter
from typing import Any, Mapping, Sequence

from adapters.datasets.locomo import LoCoMoAdapter
from adapters.memory.raw_turn_backend import RawTurnMemoryBackend
from experience_control.core.models import (
    CandidatePool,
    MemoryBundle,
    MemoryRelation,
    OnlineTask,
    ReaderResult,
)
from experience_control.evaluation import (
    JudgeRunner,
    RoleTrackedMarkdownModel,
    UsageRecorder,
    answer_f1,
)
from experience_control.feedback.leakage_sanitizer import LeakageSanitizer
from experience_control.feedback.set_contribution_reviewer import (
    PROMPT_VERSION as REVIEW_PROMPT_VERSION,
    SetContributionReview,
    SetContributionReviewer,
)
from experience_control.reader import ContentCachedReader
from experience_control.retrieval import EmbeddingCache
from experience_control.retrieval.hybrid_retriever import (
    HybridRetriever,
    apply_sidecar_adjustments,
)
from experience_control.retrieval.token_chunker import (
    PREPROCESSING_VERSION,
    TokenChunker,
)
from experience_control.selection.set_selector import (
    PROMPT_VERSION as SELECT_PROMPT_VERSION,
    SetSelector,
)
from experience_control.selection.set_verifier import (
    PROMPT_VERSION as VERIFY_PROMPT_VERSION,
    SetVerifier,
)
from experience_control.storage import CachedMarkdownModel, SidecarStore
from experiments.run_longmemeval_nested import ExplicitModel, _configure_siliconflow
from experiments.run_longmemeval_set_selection import (
    QUERY_PREPROCESSING_VERSION,
    SetSelectionExperimentConfig,
    build_set_task,
)
from experiments.scientific_common import (
    EMBEDDING_MODEL_ID,
    MODEL_ID,
    ROOT,
    TEMPERATURE,
    append_jsonl,
    canonical_hash,
    git_commit,
    jsonl_rows,
)


METHODS = ("C0", "C1", "C2", "C3", "C4", "C5", "C6")
WRITEBACK_METHODS = {"C2", "C3", "C4", "C6"}
PROTOCOL = "locomo-set-evolution-v1"
TRANSFER_MANIFEST = ROOT / "manifests" / "locomo_transfer_chains.json"
REPORT_PATH = ROOT / "reports" / "LoCoMo_反馈更新与选择性迁移.md"
EVIDENCE_REGISTRY = {
    "embedding": {
        "evidence_id": "LoCoMo候选召回与关系扩展",
        "paper_target": "LoCoMo候选与成本分析表",
    },
    "set_selector": {
        "evidence_id": "LoCoMo最小充分经验集选择",
        "paper_target": "LoCoMo选择与迁移主表",
    },
    "set_verifier": {
        "evidence_id": "LoCoMo集合充分性验证",
        "paper_target": "LoCoMo选择成本表",
    },
    "reader": {
        "evidence_id": "LoCoMo相关与无关后续任务结果",
        "paper_target": "LoCoMo选择性迁移主表",
    },
    "judge": {
        "evidence_id": "LoCoMo固定语义评价",
        "paper_target": "LoCoMo迁移与失败类型表",
    },
    "set_contribution_reviewer": {
        "evidence_id": "LoCoMo共享集合贡献复盘",
        "paper_target": "LoCoMo反馈粒度与写回消融表",
    },
}


def _attribute_usage(value: Mapping[str, Any]) -> dict[str, Any]:
    role = str(value.get("role", ""))
    return {
        **dict(value),
        **EVIDENCE_REGISTRY.get(
            role,
            {
                "evidence_id": "未登记角色",
                "paper_target": "不得进入正式统计",
            },
        ),
    }


@dataclass(frozen=True)
class LocomoSetEvolutionConfig:
    retrieval_depth: int = 50
    candidate_k: int = 12
    selected_k: int = 4
    selected_token_limit: int = 2048
    rrf_k: int = 60
    priority_step: float = 0.0001
    verification_confidence_threshold: float = 0.7
    max_parse_retries: int = 2
    model_id: str = MODEL_ID
    embedding_model_id: str = EMBEDDING_MODEL_ID
    temperature: float = TEMPERATURE
    chunker_version: str = PREPROCESSING_VERSION
    query_preprocessing_version: str = QUERY_PREPROCESSING_VERSION
    random_seed: int = 20260822

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_transfer_manifest(path: Path = TRANSFER_MANIFEST) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if (
        value.get("dataset") != "LoCoMo"
        or value.get("status") != "frozen_before_method_results"
        or tuple(value.get("development_conversations", ())) != (
            "conv-26",
            "conv-30",
        )
        or len(value.get("unseen_test_conversations", ())) != 8
    ):
        raise ValueError("invalid frozen LoCoMo transfer manifest")
    return value


def _result_value(result) -> dict[str, Any]:
    return {
        **asdict(result.result),
        "cache_key": result.cache_key,
        "cached": result.cached,
    }


def _chain_key(chain_id: str) -> str:
    return hashlib.sha256(chain_id.encode("utf-8")).hexdigest()[:20]


def _review_from_dict(value: Mapping[str, Any]) -> SetContributionReview:
    from experience_control.feedback.set_contribution_reviewer import (
        SetContributionItem,
        SetContributionRelation,
    )

    return SetContributionReview(
        items=tuple(SetContributionItem(**item) for item in value.get("items", ())),
        relations=tuple(
            SetContributionRelation(**relation)
            for relation in value.get("relations", ())
        ),
        raw_markdown=str(value.get("raw_markdown", "")),
        raw_attempts=tuple(value.get("raw_attempts", ())),
        prompt_version=str(value.get("prompt_version", REVIEW_PROMPT_VERSION)),
    )


class LocomoSetEvolutionRunner:
    def __init__(
        self,
        *,
        split: str,
        commit: str,
        transfer_manifest: Mapping[str, Any],
        tasks: Mapping[str, OnlineTask],
        evaluation: Mapping[str, Mapping[str, Any]],
        output_root: Path,
        embedder,
        tokenizer,
        model_factory,
        config: LocomoSetEvolutionConfig | None = None,
        report_path: Path | None = REPORT_PATH,
    ):
        if split not in {"development", "main_test"}:
            raise ValueError("split must be development or main_test")
        self.split = split
        self.commit = commit
        self.manifest = dict(transfer_manifest)
        self.tasks = dict(tasks)
        self.evaluation = dict(evaluation)
        self.output_root = Path(output_root)
        self.embedder = embedder
        self.tokenizer = tokenizer
        self.model_factory = model_factory
        self.config = config or LocomoSetEvolutionConfig()
        self.report_path = report_path
        self.conversations = tuple(
            self.manifest[
                "development_conversations"
                if split == "development"
                else "unseen_test_conversations"
            ]
        )
        chain_task_ids = {
            chain[key]
            for conversation_id in self.conversations
            for chain in self.manifest["chains"][conversation_id]
            for key in (
                "source_question_id",
                "related_question_id",
                "unrelated_question_id",
            )
        }
        if not chain_task_ids.issubset(self.tasks) or not chain_task_ids.issubset(
            self.evaluation
        ):
            raise ValueError("tasks and evaluation must cover every frozen transfer chain")
        self.usage = UsageRecorder(self.output_root / "usage.jsonl")
        self.embedding_usage_path = self.output_root / "embedding_usage.jsonl"
        self.embedding_cache = EmbeddingCache(
            ROOT / "runs" / "scientific" / "cache" / "embeddings"
        )
        self.retriever = HybridRetriever(
            candidate_k=self.config.retrieval_depth, rrf_k=self.config.rrf_k
        )
        self.config_payload = {
            "protocol": PROTOCOL,
            "git_commit": commit,
            "split": split,
            "manifest_hash": canonical_hash(self.manifest),
            "config": self.config.to_dict(),
            "prompt_versions": {
                "selector": SELECT_PROMPT_VERSION,
                "verifier": VERIFY_PROMPT_VERSION,
                "reader": "fixed-reader-v1",
                "judge": "judge-markdown-v1",
                "reviewer": REVIEW_PROMPT_VERSION,
            },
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
            self._model(task_id, "reader", "fixed-reader-v1"),
            self.output_root / "cache" / "reader_results.jsonl",
            model_id=self.config.model_id,
            temperature=self.config.temperature,
            max_retries=self.config.max_parse_retries,
        )

    def _judge(self, task_id: str) -> JudgeRunner:
        return JudgeRunner(
            self.model_factory(task_id, "judge"),
            self.output_root / "cache" / "judge_results.jsonl",
            usage_recorder=self.usage,
            temperature=self.config.temperature,
            max_parse_retries=self.config.max_parse_retries,
            judge_id=f"{self.config.model_id}:fixed-markdown-judge",
        )

    def _pool(
        self, task: OnlineTask, sidecar: SidecarStore
    ) -> tuple[CandidatePool, dict[str, Any]]:
        os.environ["EXPERIENCE_EMBEDDING_USAGE_LOG_PATH"] = str(
            self.embedding_usage_path
        )
        os.environ["EXPERIENCE_EMBEDDING_TASK_ID"] = task.task_id
        bundles = RawTurnMemoryBackend().build(task)
        chunked = TokenChunker(self.tokenizer).chunk(bundles)
        turn_vectors = self.embedding_cache.texts(
            [chunk.text for chunk in chunked.chunks],
            model=self.config.embedding_model_id,
            preprocessing_version=self.config.chunker_version,
            embedder=self.embedder,
            batch_size=96,
            normalize=True,
        )
        query_vector = self.embedding_cache.texts(
            [task.question],
            model=self.config.embedding_model_id,
            preprocessing_version=self.config.query_preprocessing_version,
            embedder=self.embedder,
            batch_size=1,
            normalize=True,
        )
        base = self.retriever.retrieve(
            task_id=task.task_id,
            question=task.question,
            temporal_anchor=task.temporal_anchor,
            chunked=chunked,
            chunk_embeddings=turn_vectors.vectors,
            query_embedding=query_vector.vectors,
        ).pool
        pool = apply_sidecar_adjustments(
            base,
            sidecar,
            candidate_k=self.config.candidate_k,
            priority_step=self.config.priority_step,
        )
        return pool, {
            "candidate_pool_hash": canonical_hash(pool.to_dict()),
            "turn_cache_hits": list(turn_vectors.cache_hits),
            "query_cache_hit": query_vector.cache_hit,
        }

    def _select(
        self,
        task: OnlineTask,
        pool: CandidatePool,
        *,
        condition: str,
    ) -> tuple[tuple[MemoryBundle, ...], dict[str, Any]]:
        if condition == "C0":
            selected = tuple(pool.candidates[: self.config.selected_k])
            return selected, {
                "mode": "hybrid_top4",
                "selected_memory_ids": [bundle.memory_id for bundle in selected],
                "model_call_count": 0,
            }
        brief = build_set_task(task, SetSelectionExperimentConfig())
        base = SetSelector(
            self._model(task.task_id, "set_selector", SELECT_PROMPT_VERSION),
            temperature=self.config.temperature,
            max_parse_retries=self.config.max_parse_retries,
            confidence_threshold=self.config.verification_confidence_threshold,
        ).select(
            brief,
            pool,
            max_selected_items=self.config.selected_k,
            max_selected_tokens=self.config.selected_token_limit,
        )
        verified = SetVerifier(
            self._model(task.task_id, "set_verifier", VERIFY_PROMPT_VERSION),
            temperature=self.config.temperature,
            max_parse_retries=self.config.max_parse_retries,
        ).verify(
            brief,
            pool,
            base,
            max_selected_items=self.config.selected_k,
            max_selected_tokens=self.config.selected_token_limit,
        )
        return verified.selected_bundles, {
            "mode": "minimum_sufficient_set_with_optional_verification",
            "base": base.to_dict(),
            "verification": verified.to_dict(),
            "selected_memory_ids": [
                bundle.memory_id for bundle in verified.selected_bundles
            ],
            "model_call_count": base.model_call_count + verified.model_call_count,
        }

    def _answer(
        self,
        task: OnlineTask,
        sidecar: SidecarStore,
        *,
        condition: str,
    ) -> tuple[dict[str, Any], tuple[MemoryBundle, ...], ReaderResult]:
        pool, retrieval = self._pool(task, sidecar)
        selected, selection = self._select(task, pool, condition=condition)
        brief = build_set_task(task, SetSelectionExperimentConfig())
        reader = self._reader(task.task_id).answer(brief, selected)
        label = self.evaluation[task.task_id]
        judge = self._judge(task.task_id).evaluate_offline(
            task_id=f"{task.task_id}:{condition}",
            question=task.question,
            reference_answer=str(label["answer"]),
            predicted_answer=reader.result.answer,
        )
        evidence = set(str(value) for value in label.get("evidence", ()))
        selected_evidence = {
            turn_id for bundle in selected for turn_id in bundle.source_turn_ids
        }
        result = {
            "condition": condition,
            "candidate_pool": pool.to_dict(),
            "retrieval": retrieval,
            "selection": selection,
            "selected_memory_ids": [bundle.memory_id for bundle in selected],
            "reader": _result_value(reader),
            "judge": asdict(judge),
            "metrics": {
                "answer_f1": answer_f1(reader.result.answer, str(label["answer"])),
                "judge_correct": judge.correct,
                "evidence_recall": (
                    None
                    if not evidence
                    else len(evidence & selected_evidence) / len(evidence)
                ),
            },
        }
        return result, selected, reader.result

    def _source(self, chain: Mapping[str, Any]) -> dict[str, Any]:
        task_id = str(chain["source_question_id"])
        task = self.tasks[task_id]
        empty = SidecarStore(
            self.output_root / "source_sidecars" / _chain_key(str(chain["chain_id"]))
        )
        result, selected, reader = self._answer(task, empty, condition="C1")
        if selected:
            review = SetContributionReviewer(
                self._model(task_id, "set_contribution_reviewer", REVIEW_PROMPT_VERSION),
                temperature=self.config.temperature,
                max_parse_retries=self.config.max_parse_retries,
            ).review(
                build_set_task(task, SetSelectionExperimentConfig()),
                selected,
                reader,
                result_correct=bool(result["judge"]["correct"]),
            )
        else:
            review = SetContributionReview((), (), "", ())
        return {
            "task_id": task_id,
            "result": result,
            "selected_bundles": [bundle.to_dict() for bundle in selected],
            "review": review.to_dict(),
        }

    def _updates(
        self,
        method: str,
        chain: Mapping[str, Any],
        source: Mapping[str, Any],
    ) -> list[dict[str, Any]]:
        selected = [
            MemoryBundle.from_dict(value) for value in source["selected_bundles"]
        ]
        review = _review_from_dict(source["review"])
        correct = bool(source["result"]["judge"]["correct"])
        by_id = {item.memory_id: item for item in review.items}
        relations_by_source: dict[str, list[MemoryRelation]] = defaultdict(list)
        for relation in review.relations:
            relations_by_source[relation.source_memory_id].append(
                MemoryRelation(relation.relation_type, relation.target, relation.note)
            )
        values = []
        for bundle in selected:
            item = by_id.get(bundle.memory_id)
            label = item.label if item else ("有帮助" if correct else "造成误导")
            priority = {
                "有帮助": 1,
                "无明显作用": 0,
                "造成误导": -1,
            }[label]
            values.append(
                {
                    "source_memory_id": bundle.memory_id,
                    "label": label,
                    "priority_delta": priority,
                    "usage_note": "" if item is None else item.usage_guidance,
                    "relations": [
                        asdict(value) for value in relations_by_source[bundle.memory_id]
                    ],
                }
            )
        if method == "C2":
            return [
                {
                    **value,
                    "priority_delta": 1 if correct else -1,
                    "usage_note": "",
                    "relations": [],
                }
                for value in values
            ]
        if method == "C3":
            return [
                {**value, "usage_note": "", "relations": []} for value in values
            ]
        if method == "C4":
            return values
        if method == "C5":
            return values
        if method == "C6":
            shuffled = list(values)
            random.Random(
                f"{self.config.random_seed}:{chain['chain_id']}:C6"
            ).shuffle(shuffled)
            if len(shuffled) > 1 and shuffled == values:
                shuffled = shuffled[1:] + shuffled[:1]
            return [
                {
                    **source_value,
                    "target_memory_id": target.memory_id,
                }
                for target, source_value in zip(selected, shuffled)
            ]
        return []

    def _apply_updates(
        self,
        method: str,
        chain: Mapping[str, Any],
        source: Mapping[str, Any],
        sidecar: SidecarStore,
    ) -> list[dict[str, Any]]:
        updates = self._updates(method, chain, source)
        source_task = self.tasks[str(chain["source_question_id"])]
        source_label = self.evaluation[source_task.task_id]
        sanitizer = LeakageSanitizer()
        applied = []
        for value in updates:
            target = str(value.get("target_memory_id", value["source_memory_id"]))
            relations = tuple(MemoryRelation(**item) for item in value["relations"])
            sanitizer.validate(
                [value["usage_note"], *(relation.note for relation in relations)],
                forbidden_texts=(
                    source_task.question,
                    str(source_label["answer"]),
                    str(source["result"]["reader"]["answer"]),
                ),
            )
            if (
                method != "C5"
                and sidecar.get(target).provenance.get("chain_id")
                != chain["chain_id"]
            ):
                sidecar.append(
                    target,
                    usage_notes=(value["usage_note"],) if value["usage_note"] else (),
                    priority_delta=int(value["priority_delta"]),
                    relations=relations,
                    provenance={
                        "chain_id": str(chain["chain_id"]),
                        "source_task_id": source_task.task_id,
                        "review_label": str(value["label"]),
                    },
                )
            applied.append({**value, "target_memory_id": target})
        return applied

    def _chain_path(self, conversation_id: str) -> Path:
        return self.output_root / conversation_id / "chains.jsonl"

    def _run_chain(self, conversation_id: str, chain: Mapping[str, Any]) -> dict[str, Any]:
        path = self._chain_path(conversation_id)
        existing = {
            str(row["chain_id"]): row
            for row in jsonl_rows(path)
            if row.get("config_hash") == self.config_hash
        }
        if chain["chain_id"] in existing:
            return existing[chain["chain_id"]]
        usage_before = len(self.usage.records())
        embedding_before = len(jsonl_rows(self.embedding_usage_path))
        source = self._source(chain)
        downstream = {}
        applied_updates = {}
        for method in METHODS:
            sidecar = SidecarStore(
                self.output_root
                / conversation_id
                / "sidecars"
                / _chain_key(str(chain["chain_id"]))
                / method
            )
            applied_updates[method] = self._apply_updates(
                method, chain, source, sidecar
            )
            method_results = []
            for role in chain["downstream_order"]:
                task_id = str(chain[f"{role}_question_id"])
                result, _, _ = self._answer(
                    self.tasks[task_id], sidecar, condition=method
                )
                method_results.append({"role": role, "task_id": task_id, **result})
            downstream[method] = method_results
        row = {
            "status": "complete",
            "protocol": PROTOCOL,
            "split": self.split,
            "conversation_id": conversation_id,
            "chain_id": chain["chain_id"],
            "git_commit": self.commit,
            "config_hash": self.config_hash,
            "config": self.config_payload,
            "source": source,
            "applied_updates": applied_updates,
            "downstream": downstream,
            "api_usage": [
                _attribute_usage(record.to_dict())
                for record in self.usage.records()[usage_before:]
            ]
            + [
                _attribute_usage(value)
                for value in jsonl_rows(self.embedding_usage_path)[
                    embedding_before:
                ]
            ],
        }
        append_jsonl(path, row)
        return row

    def run(self, *, limit: int | None = None) -> int:
        pending = [
            (conversation_id, chain)
            for conversation_id in self.conversations
            for chain in self.manifest["chains"][conversation_id]
        ]
        if limit is not None:
            pending = pending[:limit]
        completed = 0
        started = perf_counter()
        for conversation_id, chain in pending:
            before = len(jsonl_rows(self._chain_path(conversation_id)))
            self._run_chain(conversation_id, chain)
            after = len(jsonl_rows(self._chain_path(conversation_id)))
            completed += int(after > before)
            progress = {
                "status": "running",
                "stage": f"LoCoMo {self.split} set evolution",
                "completed": sum(
                    len(jsonl_rows(self._chain_path(value)))
                    for value in self.conversations
                ),
                "expected": sum(
                    len(self.manifest["chains"][value])
                    for value in self.conversations
                ),
                "last_successful_chain": chain["chain_id"],
                "elapsed_seconds": perf_counter() - started,
                "config_hash": self.config_hash,
            }
            (self.output_root / "progress.json").write_text(
                json.dumps(progress, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
                newline="\n",
            )
            if self.report_path is not None:
                write_report(self.output_root.parent, self.report_path)
        return completed


def _rate(values: Sequence[bool]) -> float | None:
    return None if not values else sum(values) / len(values)


def write_report(base_root: Path, report_path: Path = REPORT_PATH) -> Path:
    rows = []
    for path in base_root.glob("*/**/chains.jsonl"):
        rows.extend(jsonl_rows(path))
    lines = [
        "# LoCoMo 反馈更新与选择性迁移",
        "",
        "研究问题：同一次集合贡献复盘形成的不同写回策略，是否对共享经验来源的后续问题产生选择性迁移。",
        "",
    ]
    if not rows:
        lines.append("尚无正式迁移链结果。")
    else:
        lines.extend(
            [
                f"累计完成迁移链：{len(rows)}",
                "",
                "| 条件 | 相关 Judge Accuracy | 相关 F1 | 无关 Judge Accuracy | 无关 F1 | 相对 C1 选择性迁移 |",
                "|---|---:|---:|---:|---:|---:|",
            ]
        )
        method_values = {}
        for method in METHODS:
            related = [
                item
                for row in rows
                for item in row["downstream"][method]
                if item["role"] == "related"
            ]
            unrelated = [
                item
                for row in rows
                for item in row["downstream"][method]
                if item["role"] == "unrelated"
            ]
            values = {
                "related_accuracy": _rate(
                    [bool(item["metrics"]["judge_correct"]) for item in related]
                ),
                "related_f1": mean(
                    item["metrics"]["answer_f1"] for item in related
                ),
                "unrelated_accuracy": _rate(
                    [bool(item["metrics"]["judge_correct"]) for item in unrelated]
                ),
                "unrelated_f1": mean(
                    item["metrics"]["answer_f1"] for item in unrelated
                ),
            }
            method_values[method] = values
        baseline = method_values["C1"]
        for method in METHODS:
            values = method_values[method]
            selective = (
                values["related_accuracy"]
                - baseline["related_accuracy"]
                - (values["unrelated_accuracy"] - baseline["unrelated_accuracy"])
            )
            lines.append(
                f"| {method} | {values['related_accuracy']:.4f} | "
                f"{values['related_f1']:.4f} | {values['unrelated_accuracy']:.4f} | "
                f"{values['unrelated_f1']:.4f} | {selective:.4f} |"
            )
        source_correct = [bool(row["source"]["result"]["judge"]["correct"]) for row in rows]
        lines.extend(
            [
                "",
                f"共享源问题 Judge Accuracy：{_rate(source_correct):.4f}",
                "",
                "C2—C6 共用每条链唯一的源问题选择、Reader、Judge 与集合贡献复盘输出；条件编号不进入 Reader、Judge 或 Markdown 内容缓存键。",
            ]
        )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return report_path


def freeze_configuration(
    *, commit: str, development_root: Path, manifest: Mapping[str, Any]
) -> Path:
    expected = sum(
        len(manifest["chains"][value])
        for value in manifest["development_conversations"]
    )
    rows = [
        row
        for conversation in manifest["development_conversations"]
        for row in jsonl_rows(development_root / conversation / "chains.jsonl")
    ]
    if len(rows) != expected or any(
        row.get("git_commit") != commit or row.get("status") != "complete"
        for row in rows
    ):
        raise RuntimeError("all frozen LoCoMo development chains must complete")
    config_hashes = {row["config_hash"] for row in rows}
    configs = {canonical_hash(row["config"]) for row in rows}
    if len(config_hashes) != 1 or len(configs) != 1:
        raise ValueError("LoCoMo development results mix configurations")
    value = {
        "status": "frozen_after_complete_development_chains",
        "git_commit": commit,
        "development_chain_count": len(rows),
        "config_hash": rows[0]["config_hash"],
        "config": rows[0]["config"]["config"],
        "prompt_versions": rows[0]["config"]["prompt_versions"],
    }
    path = development_root.parent / "frozen_configuration.json"
    payload = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") != payload:
        raise FileExistsError(f"refusing to overwrite frozen configuration: {path}")
    path.write_text(payload, encoding="utf-8", newline="\n")
    return path


def _real_dependencies():
    _configure_siliconflow()
    from llm.controller import LLM
    from llm.embeddings import get_openai_embedding
    from transformers import AutoTokenizer

    def model_factory(task_id: str, role: str):
        return ExplicitModel(LLM(), MODEL_ID)

    def embedder(texts: Sequence[str]):
        return get_openai_embedding(
            list(texts), model=EMBEDDING_MODEL_ID, batch_size=96
        )

    tokenizer = AutoTokenizer.from_pretrained(EMBEDDING_MODEL_ID, use_fast=True)
    if not getattr(tokenizer, "is_fast", False):
        raise RuntimeError("raw-turn-chunk-v3 requires a fast BGE-M3 tokenizer")
    return model_factory, embedder, tokenizer


def run_cli(split: str, *, limit: int | None = None) -> int:
    manifest = load_transfer_manifest()
    commit = git_commit(require_clean=True)
    output_name = "dev" if split == "development" else "test"
    base = ROOT / "runs" / "scientific" / "locomo_set" / commit
    output_root = base / output_name
    config = LocomoSetEvolutionConfig()
    if split == "main_test":
        frozen_path = base / "frozen_configuration.json"
        if not frozen_path.is_file():
            raise RuntimeError("main_test requires --freeze-config after development")
        frozen = json.loads(frozen_path.read_text(encoding="utf-8"))
        if (
            frozen.get("status") != "frozen_after_complete_development_chains"
            or frozen.get("git_commit") != commit
            or frozen.get("config") != config.to_dict()
        ):
            raise ValueError("LoCoMo test configuration differs from frozen development")
    adapter = LoCoMoAdapter(ROOT / manifest["source"]["path"])
    tasks = {task.task_id: task for task in adapter.online_tasks()}
    evaluation = adapter.eval_labels()
    model_factory, embedder, tokenizer = _real_dependencies()
    return LocomoSetEvolutionRunner(
        split=split,
        commit=commit,
        transfer_manifest=manifest,
        tasks=tasks,
        evaluation=evaluation,
        output_root=output_root,
        embedder=embedder,
        tokenizer=tokenizer,
        model_factory=model_factory,
        config=config,
    ).run(limit=limit)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("development", "main_test"))
    parser.add_argument("--limit", type=int)
    parser.add_argument("--freeze-config", action="store_true")
    args = parser.parse_args()
    if args.freeze_config:
        manifest = load_transfer_manifest()
        commit = git_commit(require_clean=True)
        freeze_configuration(
            commit=commit,
            development_root=(
                ROOT / "runs" / "scientific" / "locomo_set" / commit / "dev"
            ),
            manifest=manifest,
        )
        return
    if args.split is None:
        parser.error("--split is required unless --freeze-config is used")
    run_cli(args.split, limit=args.limit)


if __name__ == "__main__":
    main()
