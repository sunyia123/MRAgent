from __future__ import annotations

import hashlib
import itertools
import json
import re
from dataclasses import asdict, dataclass
from typing import Any, Literal, Sequence

from experience_control.core.config import SelectionConfig
from experience_control.core.models import CandidatePool, MemoryBundle, OnlineTask, TaskBrief
from experience_control.rendering.memory_card import render_memory_card
from experience_control.selection.common import (
    MarkdownParseError,
    PairResolutionRun,
    ReplacementRecord,
    SelectionDecision,
    SelectionRun,
    SelectionStep,
    call_markdown_with_parse_retries,
)
from experience_control.selection.set_conditioned import SetConditionedSelector
from experience_control.selection.token_counter import fixed_token_count


PROMPT_VERSIONS = {
    "static_task": "static-task-v1",
    "l3_independent": "l3-independent-v2-explicit-single-label",
    "l4_incremental": "set-conditioned-selector-v1-no-brief-update",
    "l5_batch_pair": "l5-batch-pair-v1",
    "l6_batch_control": "l6-batch-independent-control-v1",
}


IndependentLabel = Literal["独立充分", "可能需要组合", "排除"]


@dataclass(frozen=True)
class IndependentDecision:
    candidate_id: str
    label: IndependentLabel
    reason: str
    raw_markdown: str
    raw_attempts: tuple[str, ...]

    @property
    def model_call_count(self) -> int:
        return len(self.raw_attempts)


@dataclass(frozen=True)
class DerivedSelection:
    condition_id: str
    selected_bundles: tuple[MemoryBundle, ...]
    base_l4_trace: dict[str, Any]
    extra_trace: dict[str, Any]
    extra_model_call_count: int
    selected_token_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "condition_id": self.condition_id,
            "selected_memory_ids": [bundle.memory_id for bundle in self.selected_bundles],
            "base_l4_trace": self.base_l4_trace,
            "extra_trace": self.extra_trace,
            "extra_model_call_count": self.extra_model_call_count,
            "selected_token_count": self.selected_token_count,
        }


def build_static_task(task: OnlineTask, *, max_selected_items: int) -> TaskBrief:
    return TaskBrief(
        task_id=task.task_id,
        objective=f"回答当前问题：{task.question}",
        known_information=(
            f"问题原文：{task.question}",
            f"问题时间：{task.temporal_anchor or '未提供'}",
            f"最多选择 {max_selected_items} 条经验",
        ),
        unresolved_requirements=("判断候选经验能否独立或增量支持当前问题",),
        exclusions=("不使用标准答案、官方 evidence、question_type 或 Judge 结果",),
        temporal_anchor=task.temporal_anchor,
        raw_question=task.question,
    )


class IndependentSelector:
    def __init__(self, model, *, temperature: float = 0.1, max_parse_retries: int = 2):
        self.model = model
        self.temperature = temperature
        self.max_parse_retries = max_parse_retries

    @staticmethod
    def _parse(markdown: str, candidate_id: str) -> IndependentDecision:
        if re.search(r"^(?:#{1,6}\s*)?答案\s*[：:]", markdown, re.MULTILINE):
            raise MarkdownParseError("L3 Selector 不得输出答案字段")
        label = re.search(
            r"^(?:#{1,6}\s*)?独立判断\s*[：:]\s*(.+?)\s*$",
            markdown,
            re.MULTILINE,
        )
        reason = re.search(
            r"^(?:#{1,6}\s*)?理由\s*[：:]\s*(.+?)\s*$",
            markdown,
            re.MULTILINE,
        )
        if not label or label.group(1).strip() not in {"独立充分", "可能需要组合", "排除"}:
            raise MarkdownParseError("独立判断必须是独立充分、可能需要组合或排除")
        if not reason or not reason.group(1).strip():
            raise MarkdownParseError("缺少理由")
        return IndependentDecision(
            candidate_id=candidate_id,
            label=label.group(1).strip(),  # type: ignore[arg-type]
            reason=reason.group(1).strip(),
            raw_markdown=markdown,
            raw_attempts=(markdown,),
        )

    def decide(self, task: TaskBrief, candidate: MemoryBundle) -> IndependentDecision:
        prompt = f"""# 当前问题

{task.raw_question}

# 问题时间

{task.temporal_anchor or '未提供'}

# 最大经验条数

4

# 当前候选经验

{render_memory_card(candidate)}

# 判断要求

完全独立地判断这一条候选。你看不到当前经验集、其他候选或任何前序判断。
不得回答问题，也不得推测标准答案。

# 输出格式

独立判断：只填写以下三项中的一项——独立充分 / 可能需要组合 / 排除
理由：一句具体理由
"""
        parsed = call_markdown_with_parse_retries(
            self.model,
            system_prompt=(
                "你是 L3 单条经验 Selector。每条候选必须完全独立判断，"
                "只输出要求的中文 Markdown。"
            ),
            user_prompt=prompt,
            parser=lambda raw: self._parse(raw, candidate.memory_id),
            temperature=self.temperature,
            max_retries=self.max_parse_retries,
        )
        value = parsed.value
        return IndependentDecision(
            candidate_id=value.candidate_id,
            label=value.label,
            reason=value.reason,
            raw_markdown=value.raw_markdown,
            raw_attempts=parsed.raw_attempts,
        )


def _token_count(bundles: Sequence[MemoryBundle]) -> int:
    return sum(fixed_token_count(render_memory_card(bundle)) for bundle in bundles)


def _fits(
    selected: Sequence[MemoryBundle],
    additions: Sequence[MemoryBundle],
    config: SelectionConfig,
) -> bool:
    merged = tuple(selected) + tuple(additions)
    return len(merged) <= config.max_selected_items and _token_count(merged) <= config.max_selected_tokens


def run_l3(
    task: TaskBrief,
    pool: CandidatePool,
    selector: IndependentSelector,
    config: SelectionConfig,
) -> dict[str, Any]:
    decisions = tuple(selector.decide(task, candidate) for candidate in pool.candidates[: config.max_candidates])
    by_id = {bundle.memory_id: bundle for bundle in pool.candidates}
    selected = []
    pending = []
    for decision in decisions:
        if decision.label == "可能需要组合":
            pending.append(decision.candidate_id)
        elif decision.label == "独立充分" and _fits(
            selected, (by_id[decision.candidate_id],), config
        ):
            selected.append(by_id[decision.candidate_id])
    return {
        "condition_id": "L3",
        "task_brief": task.to_dict(),
        "selected_bundles": tuple(selected),
        "selected_memory_ids": [bundle.memory_id for bundle in selected],
        "pending_candidate_ids": pending,
        "decisions": [asdict(decision) for decision in decisions],
        "model_call_count": sum(decision.model_call_count for decision in decisions),
        "selected_token_count": _token_count(selected),
        "prompt_versions": {"static_task": PROMPT_VERSIONS["static_task"], "selector": PROMPT_VERSIONS["l3_independent"]},
    }


def _pool_digest(pool: CandidatePool) -> str:
    canonical = json.dumps(pool.to_dict(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def run_l4(
    task: TaskBrief,
    pool: CandidatePool,
    selector: SetConditionedSelector,
    config: SelectionConfig,
) -> SelectionRun:
    selected: list[MemoryBundle] = []
    pending: list[MemoryBundle] = []
    excluded: list[tuple[str, str]] = []
    replacements: list[ReplacementRecord] = []
    steps: list[SelectionStep] = []
    model_calls = 0
    stop_reason = "candidate_pool_exhausted"
    for candidate in pool.candidates[: config.max_candidates]:
        if len(selected) >= config.max_selected_items:
            stop_reason = "selected_item_limit"
            break
        if _token_count(selected) >= config.max_selected_tokens:
            stop_reason = "selected_token_limit"
            break
        before = tuple(bundle.memory_id for bundle in selected)
        decision = selector.decide(task, selected, candidate)
        model_calls += decision.model_call_count
        if decision.action == "纳入":
            if _fits(selected, (candidate,), config):
                selected.append(candidate)
                applied, note = "纳入", decision.reason
            else:
                applied, note = "预算排除", "纳入后超过经验条数或 token 上限"
                excluded.append((candidate.memory_id, note))
        elif decision.action == "待组合":
            pending.append(candidate)
            applied, note = "待组合", decision.reason
        elif decision.action == "排除":
            excluded.append((candidate.memory_id, decision.reason))
            applied, note = "排除", decision.reason
        else:
            target_index = next(
                (index for index, bundle in enumerate(selected) if bundle.memory_id == decision.replacement_target_id),
                None,
            )
            if target_index is None:
                raise ValueError("L4 replacement target disappeared")
            without_target = selected[:target_index] + selected[target_index + 1 :]
            if _fits(without_target, (candidate,), config):
                removed = selected[target_index]
                selected[target_index] = candidate
                replacements.append(
                    ReplacementRecord(removed.memory_id, candidate.memory_id, decision.reason)
                )
                applied, note = "替换", decision.reason
            else:
                applied, note = "预算排除", "替换后超过经验 token 上限"
                excluded.append((candidate.memory_id, note))
        steps.append(
            SelectionStep(
                candidate_id=candidate.memory_id,
                task_brief=task,
                decision=decision,
                selected_before=before,
                selected_after=tuple(bundle.memory_id for bundle in selected),
                applied_action=applied,
                application_note=note,
            )
        )
        if not decision.continue_checking:
            stop_reason = "selector_stop"
            break
    return SelectionRun(
        task_id=task.task_id,
        mode="set_conditioned",
        final_task_brief=task,
        selected_bundles=tuple(selected),
        pending_candidate_ids=tuple(bundle.memory_id for bundle in pending),
        excluded_reasons=tuple(excluded),
        replacements=tuple(replacements),
        steps=tuple(steps),
        pair_run=PairResolutionRun(False, "L4 不运行组合判断", ()),
        selected_token_count=_token_count(selected),
        model_call_count=model_calls,
        pair_check_count=0,
        stop_reason=stop_reason,
        candidate_pool_digest=_pool_digest(pool),
    )


@dataclass(frozen=True)
class BatchChoice:
    selected_ids: tuple[str, ...]
    reason: str
    resolved_information: str
    raw_markdown: str
    raw_attempts: tuple[str, ...]


def _fields(markdown: str) -> dict[str, str]:
    fields = {}
    for name in ("最佳联合经验", "补充经验", "理由", "联合后补足的信息", "复核结论"):
        match = re.search(rf"^(?:#{{1,6}}\s*)?{name}\s*[：:]\s*(.+?)\s*$", markdown, re.MULTILINE)
        if match:
            fields[name] = match.group(1).strip()
    return fields


def _parse_batch_choice(
    markdown: str, *, allowed_ids: set[str], pair: bool
) -> BatchChoice:
    if re.search(r"^(?:#{1,6}\s*)?答案\s*[：:]", markdown, re.MULTILINE):
        raise MarkdownParseError("派生条件不得输出答案字段")
    fields = _fields(markdown)
    choice_field = "最佳联合经验" if pair else "补充经验"
    raw_ids = fields.get(choice_field, "")
    selected = tuple(
        value for value in re.split(r"[,，、\s]+", raw_ids) if value and value != "无"
    )
    expected_count = 2 if pair else 1
    if selected and (len(selected) != expected_count or len(set(selected)) != expected_count):
        raise MarkdownParseError(f"{choice_field}必须填写 {expected_count} 条不同经验或无")
    if any(memory_id not in allowed_ids for memory_id in selected):
        raise MarkdownParseError(f"{choice_field}包含不在待组合集合中的经验")
    if not fields.get("理由"):
        raise MarkdownParseError("缺少理由")
    return BatchChoice(
        selected_ids=selected,
        reason=fields["理由"],
        resolved_information=fields.get("联合后补足的信息") or fields.get("复核结论", "无"),
        raw_markdown=markdown,
        raw_attempts=(markdown,),
    )


def _derive(
    condition_id: str,
    task: TaskBrief,
    pool: CandidatePool,
    l4: SelectionRun,
    model,
    config: SelectionConfig,
) -> DerivedSelection:
    by_id = {bundle.memory_id: bundle for bundle in pool.candidates}
    pending = tuple(by_id[memory_id] for memory_id in l4.pending_candidate_ids[:4])
    base = l4.to_dict()
    if len(pending) < 2:
        return DerivedSelection(
            condition_id,
            l4.selected_bundles,
            base,
            {"triggered": False, "reason": "待组合候选不足两条", "raw_attempts": []},
            0,
            l4.selected_token_count,
        )
    cards = "\n\n".join(render_memory_card(bundle) for bundle in pending)
    current = "\n\n".join(render_memory_card(bundle) for bundle in l4.selected_bundles) or "无"
    if condition_id == "L5":
        pair_lines = "\n".join(
            f"{index}. {left.memory_id} + {right.memory_id}"
            for index, (left, right) in enumerate(
                itertools.combinations(pending, 2), start=1
            )
        )
        prompt = f"""# 当前问题

{task.raw_question}

# L4 最终经验集

{current}

# 待组合候选（冻结顺序）

{cards}

# 本次批量检查的候选对（最多六对）

{pair_lines}

# 判断要求

一次性检查以上候选中最多六个候选对，只选择一对必须联合使用的最佳经验；没有则写“无”。不得回答问题。

# 输出格式

最佳联合经验：M1, M2 或 无
理由：一句具体理由
联合后补足的信息：联合后新增了什么；没有则写“无”
"""
        field_pair = True
        system = "你是 L5 批量 Pair Selector，只进行一次候选组合判断。"
        version = PROMPT_VERSIONS["l5_batch_pair"]
    else:
        prompt = f"""# 当前问题

{task.raw_question}

# L4 最终经验集

{current}

# 待复核候选（与 L5 数量相同）

{cards}

# 判断要求

逐条独立复核以上候选，只能补充一条单独有效的经验或不补充。禁止比较候选关系、禁止判断互补、不得回答问题。

# 输出格式

补充经验：一条经验 ID 或 无
理由：一句具体理由
复核结论：该单条经验补足了什么；没有则写“无”
"""
        field_pair = False
        system = "你是 L6 等调用单候选复核器，不得进行候选组合推理。"
        version = PROMPT_VERSIONS["l6_batch_control"]
    parsed = call_markdown_with_parse_retries(
        model,
        system_prompt=system,
        user_prompt=prompt,
        parser=lambda raw: _parse_batch_choice(
            raw, allowed_ids={bundle.memory_id for bundle in pending}, pair=field_pair
        ),
        temperature=config.selector_temperature,
        max_retries=config.max_parse_retries,
    )
    choice = parsed.value
    additions = tuple(by_id[memory_id] for memory_id in choice.selected_ids)
    selected = l4.selected_bundles
    applied = bool(additions) and _fits(selected, additions, config)
    if applied:
        selected = selected + additions
    return DerivedSelection(
        condition_id,
        selected,
        base,
        {
            "triggered": True,
            "candidate_ids": [bundle.memory_id for bundle in pending],
            "selected_ids": list(choice.selected_ids),
            "applied": applied,
            "reason": choice.reason,
            "resolved_information": choice.resolved_information,
            "raw_markdown": choice.raw_markdown,
            "raw_attempts": list(parsed.raw_attempts),
            "prompt_version": version,
        },
        len(parsed.raw_attempts),
        _token_count(selected),
    )


def derive_l5_l6(
    task: TaskBrief,
    pool: CandidatePool,
    l4: SelectionRun,
    *,
    pair_model,
    control_model,
    config: SelectionConfig,
) -> tuple[DerivedSelection, DerivedSelection]:
    l5 = _derive("L5", task, pool, l4, pair_model, config)
    l6 = _derive("L6", task, pool, l4, control_model, config)
    if l5.extra_model_call_count != l6.extra_model_call_count:
        raise RuntimeError("L5 and L6 must use the same number of extra calls")
    if l5.extra_trace.get("candidate_ids") != l6.extra_trace.get("candidate_ids"):
        raise RuntimeError("L5 and L6 must inspect the same pending candidates")
    return l5, l6
