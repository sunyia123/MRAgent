from __future__ import annotations

from collections.abc import Callable, Sequence

from experience_control.core.config import SelectionConfig
from experience_control.core.models import CandidatePool, MemoryBundle, TaskBrief
from experience_control.core.run_context import SelectionRunContext
from experience_control.rendering.memory_card import render_memory_card
from experience_control.selection.common import (
    PairResolutionRun,
    ReplacementRecord,
    SelectionDecision,
    SelectionRun,
    SelectionStep,
)
from experience_control.selection.pair_resolver import PairResolver
from experience_control.selection.pointwise import PointwiseSelector
from experience_control.selection.set_conditioned import SetConditionedSelector
from experience_control.selection.token_counter import fixed_token_count
from experience_control.task.brief_updater import TaskBriefUpdater


def build_selection_controller(
    config: SelectionConfig, model
) -> "SelectionController":
    kwargs = {
        "brief_updater": TaskBriefUpdater(
            model,
            temperature=config.selector_temperature,
            max_parse_retries=config.max_parse_retries,
        )
    }
    if config.mode in {"pointwise", "call_budget_control"}:
        kwargs["pointwise_selector"] = PointwiseSelector(
            model,
            temperature=config.selector_temperature,
            max_parse_retries=config.max_parse_retries,
        )
    if config.mode in {"set_conditioned", "pair_aware"}:
        kwargs["set_conditioned_selector"] = SetConditionedSelector(
            model,
            temperature=config.selector_temperature,
            max_parse_retries=config.max_parse_retries,
        )
    if config.mode == "pair_aware":
        kwargs["pair_resolver"] = PairResolver(
            model,
            temperature=config.selector_temperature,
            max_parse_retries=config.max_parse_retries,
        )
    return SelectionController(config, **kwargs)


class SelectionController:
    def __init__(
        self,
        config: SelectionConfig,
        *,
        pointwise_selector: PointwiseSelector | None = None,
        set_conditioned_selector: SetConditionedSelector | None = None,
        pair_resolver: PairResolver | None = None,
        brief_updater: TaskBriefUpdater | None = None,
        token_counter: Callable[[str], int] | None = None,
    ):
        self.config = config
        self.pointwise_selector = pointwise_selector
        self.set_conditioned_selector = set_conditioned_selector
        self.pair_resolver = pair_resolver
        self.brief_updater = brief_updater
        self.token_counter = token_counter or fixed_token_count

    def run(self, task: TaskBrief, candidate_pool: CandidatePool) -> SelectionRun:
        context = SelectionRunContext(task, candidate_pool)
        try:
            if self.config.mode == "similarity_topk":
                return self._run_similarity(context)
            return self._run_model_selection(context)
        finally:
            context.assert_pool_unchanged()

    def _run_similarity(self, context: SelectionRunContext) -> SelectionRun:
        selected: list[MemoryBundle] = []
        steps: list[SelectionStep] = []
        excluded: list[tuple[str, str]] = []
        limit = min(
            self.config.similarity_top_k,
            self.config.max_candidates,
            len(context.candidate_pool.candidates),
        )
        for candidate in context.candidate_pool.candidates[:limit]:
            before = tuple(bundle.memory_id for bundle in selected)
            if self._fits(selected, (candidate,)):
                selected.append(candidate)
                applied = "纳入"
                note = "按冻结候选顺序纳入 similarity Top-K。"
            else:
                applied = "预算排除"
                note = "纳入后将超过最终经验条数或 token 预算。"
                excluded.append((candidate.memory_id, note))
            raw = (
                f"处理：{applied}\n是否继续检查候选：是\n\n"
                f"理由：{note}\n补全的信息：未进行语义判断\n仍缺信息：未进行语义判断"
            )
            decision = SelectionDecision(
                candidate_id=candidate.memory_id,
                action="纳入" if applied == "纳入" else "排除",
                continue_checking=True,
                reason=note,
                information_gain="未进行语义判断",
                missing_information="未进行语义判断",
                replacement_target_id=None,
                raw_markdown=raw,
                raw_attempts=(),
            )
            steps.append(
                SelectionStep(
                    candidate_id=candidate.memory_id,
                    task_brief=context.task_brief,
                    decision=decision,
                    selected_before=before,
                    selected_after=tuple(bundle.memory_id for bundle in selected),
                    applied_action=applied,
                    application_note=note,
                )
            )
        return SelectionRun(
            task_id=context.task_brief.task_id,
            mode=self.config.mode,
            final_task_brief=context.task_brief,
            selected_bundles=tuple(selected),
            pending_candidate_ids=(),
            excluded_reasons=tuple(excluded),
            replacements=(),
            steps=tuple(steps),
            pair_run=PairResolutionRun(False, "当前模式不运行组合检查", ()),
            selected_token_count=self._selected_tokens(selected),
            model_call_count=0,
            pair_check_count=0,
            stop_reason="similarity_topk_complete",
            candidate_pool_digest=context.pool_digest,
        )

    def _run_model_selection(self, context: SelectionRunContext) -> SelectionRun:
        self._require_components()
        selected: list[MemoryBundle] = []
        pending: list[MemoryBundle] = []
        excluded: list[tuple[str, str]] = []
        replacements: list[ReplacementRecord] = []
        steps: list[SelectionStep] = []
        task = context.task_brief
        model_calls = 0
        stop_reason = "candidate_pool_exhausted"
        selector_declared_sufficient = False
        candidates = context.candidate_pool.candidates[: self.config.max_candidates]

        for candidate in candidates:
            remaining_calls = self.config.max_model_calls - model_calls
            if remaining_calls <= 0:
                stop_reason = "model_call_budget"
                break
            before = tuple(bundle.memory_id for bundle in selected)
            decision_task = task
            decision = self._decide(
                task, selected, candidate, max_attempts=remaining_calls
            )
            model_calls += decision.model_call_count
            applied, note = self._apply_decision(
                decision, candidate, selected, pending, excluded, replacements
            )
            if applied in {"纳入", "替换"}:
                task, update_calls = self._update_brief(
                    task,
                    selected,
                    remaining_calls=self.config.max_model_calls - model_calls,
                )
                model_calls += update_calls
            steps.append(
                SelectionStep(
                    candidate_id=candidate.memory_id,
                    task_brief=decision_task,
                    decision=decision,
                    selected_before=before,
                    selected_after=tuple(bundle.memory_id for bundle in selected),
                    applied_action=applied,
                    application_note=note,
                )
            )
            if not decision.continue_checking:
                selector_declared_sufficient = decision.action in {"纳入", "替换"}
                stop_reason = "selector_stop"
                break
            if model_calls >= self.config.max_model_calls:
                stop_reason = "model_call_budget"
                break
        else:
            if len(candidates) < len(context.candidate_pool.candidates):
                stop_reason = "candidate_check_budget"

        pair_run = PairResolutionRun(False, "当前模式不运行组合检查", ())
        if self.config.mode == "pair_aware":
            remaining_calls = self.config.max_model_calls - model_calls
            pair_run = self.pair_resolver.resolve(  # type: ignore[union-attr]
                task,
                selected,
                pending,
                current_set_sufficient=(
                    selector_declared_sufficient
                    or not bool(task.unresolved_requirements)
                ),
                remaining_pair_checks=self.config.max_pair_checks,
                remaining_model_calls=remaining_calls,
            )
            model_calls += pair_run.model_call_count
            accepted = next(
                (decision for decision in pair_run.decisions if decision.include_together),
                None,
            )
            if accepted is not None:
                by_id = {candidate.memory_id: candidate for candidate in pending}
                pair = tuple(by_id[memory_id] for memory_id in accepted.candidate_ids)
                if self._fits(selected, pair):
                    selected.extend(pair)
                    accepted_ids = set(accepted.candidate_ids)
                    pending[:] = [
                        candidate
                        for candidate in pending
                        if candidate.memory_id not in accepted_ids
                    ]
                    stop_reason = "pair_joint_include"
                    task, update_calls = self._update_brief(
                        task,
                        selected,
                        remaining_calls=self.config.max_model_calls - model_calls,
                    )
                    model_calls += update_calls
                else:
                    note = "联合纳入后将超过最终经验条数或 token 预算。"
                    excluded.extend((memory_id, note) for memory_id in accepted.candidate_ids)
                    stop_reason = "pair_selection_budget"

        return SelectionRun(
            task_id=task.task_id,
            mode=self.config.mode,
            final_task_brief=task,
            selected_bundles=tuple(selected),
            pending_candidate_ids=tuple(candidate.memory_id for candidate in pending),
            excluded_reasons=tuple(excluded),
            replacements=tuple(replacements),
            steps=tuple(steps),
            pair_run=pair_run,
            selected_token_count=self._selected_tokens(selected),
            model_call_count=model_calls,
            pair_check_count=len(pair_run.decisions),
            stop_reason=stop_reason,
            candidate_pool_digest=context.pool_digest,
        )

    def _require_components(self) -> None:
        if self.config.mode in {"pointwise", "call_budget_control"}:
            if self.pointwise_selector is None:
                raise ValueError(f"{self.config.mode} requires a pointwise selector")
        if self.config.mode in {"set_conditioned", "pair_aware"}:
            if self.set_conditioned_selector is None:
                raise ValueError(f"{self.config.mode} requires a set-conditioned selector")
        if self.config.mode == "pair_aware" and self.pair_resolver is None:
            raise ValueError("pair_aware requires a pair resolver")
        components = tuple(
            component
            for component in (
                self.pointwise_selector,
                self.set_conditioned_selector,
                self.pair_resolver,
            )
            if component is not None
        )
        for component in components:
            if component.temperature != self.config.selector_temperature:
                raise ValueError("selector temperature does not match SelectionConfig")
            if component.max_parse_retries != self.config.max_parse_retries:
                raise ValueError("selector retry budget does not match SelectionConfig")

    def _decide(
        self,
        task: TaskBrief,
        selected: Sequence[MemoryBundle],
        candidate: MemoryBundle,
        *,
        max_attempts: int,
    ) -> SelectionDecision:
        if self.config.mode in {"pointwise", "call_budget_control"}:
            return self.pointwise_selector.decide(  # type: ignore[union-attr]
                task, candidate, max_attempts=max_attempts
            )
        return self.set_conditioned_selector.decide(  # type: ignore[union-attr]
            task, selected, candidate, max_attempts=max_attempts
        )

    def _apply_decision(
        self,
        decision: SelectionDecision,
        candidate: MemoryBundle,
        selected: list[MemoryBundle],
        pending: list[MemoryBundle],
        excluded: list[tuple[str, str]],
        replacements: list[ReplacementRecord],
    ) -> tuple[str, str]:
        if decision.action == "纳入":
            if not self._fits(selected, (candidate,)):
                note = "纳入后将超过最终经验条数或 token 预算。"
                excluded.append((candidate.memory_id, note))
                return "预算排除", note
            selected.append(candidate)
            return "纳入", decision.reason
        if decision.action == "待组合":
            pending.append(candidate)
            return "待组合", decision.reason
        if decision.action == "排除":
            excluded.append((candidate.memory_id, decision.reason))
            return "排除", decision.reason

        target_id = decision.replacement_target_id
        target_index = next(
            (i for i, bundle in enumerate(selected) if bundle.memory_id == target_id),
            None,
        )
        if target_index is None:
            raise ValueError("validated replacement target disappeared from selected set")
        without_target = selected[:target_index] + selected[target_index + 1 :]
        if not self._fits(without_target, (candidate,)):
            note = "替换后将超过最终经验 token 预算。"
            excluded.append((candidate.memory_id, note))
            return "预算排除", note
        removed = selected[target_index]
        selected[target_index] = candidate
        replacements.append(
            ReplacementRecord(removed.memory_id, candidate.memory_id, decision.reason)
        )
        return "替换", decision.reason

    def _update_brief(
        self,
        task: TaskBrief,
        selected: Sequence[MemoryBundle],
        *,
        remaining_calls: int,
    ) -> tuple[TaskBrief, int]:
        if self.brief_updater is None:
            return task, 0
        if remaining_calls <= 0:
            return task, 0
        result = self.brief_updater.update(
            task, selected, max_attempts=remaining_calls
        )
        return result.task_brief, result.model_call_count

    def _fits(
        self,
        selected: Sequence[MemoryBundle],
        additions: Sequence[MemoryBundle],
    ) -> bool:
        merged = tuple(selected) + tuple(additions)
        return (
            len(merged) <= self.config.max_selected_items
            and self._selected_tokens(merged) <= self.config.max_selected_tokens
        )

    def _selected_tokens(self, bundles: Sequence[MemoryBundle]) -> int:
        return sum(self.token_counter(render_memory_card(bundle)) for bundle in bundles)
