from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Sequence

from experience_control.audit.repeated_runs import repeat_call
from experience_control.core.models import CandidatePool, MemoryBundle, ReaderResult, TaskBrief


@dataclass(frozen=True)
class InterventionResult:
    condition: str
    repeat_index: int
    active_memory_ids: tuple[str, ...]
    answer: str
    cited_memory_ids: tuple[str, ...]
    f1: float | None
    judge: float | None
    raw_response: str


class InterventionRunner:
    """Run eval-only reader interventions against an already frozen candidate pool."""

    def __init__(
        self,
        reader,
        *,
        f1_scorer: Callable[[str, str], float] | None = None,
        judge_scorer: Callable[[str, str, str], float] | None = None,
    ):
        self.reader = reader
        self.f1_scorer = f1_scorer
        self.judge_scorer = judge_scorer

    def run(
        self,
        task: TaskBrief,
        pool: CandidatePool,
        selected_memory_ids: Sequence[str],
        *,
        reference_answer: str | None = None,
        addition_memory_ids: Sequence[str] = (),
        pair_memory_ids: tuple[str, str] | None = None,
        repeats: int = 1,
    ) -> tuple[InterventionResult, ...]:
        by_id = {bundle.memory_id: bundle for bundle in pool.candidates}
        selected = tuple(selected_memory_ids)
        requested = set(selected) | set(addition_memory_ids) | set(pair_memory_ids or ())
        unknown = requested.difference(by_id)
        if unknown:
            raise ValueError(f"intervention memories are outside frozen pool: {sorted(unknown)}")
        if len(set(selected)) != len(selected):
            raise ValueError("selected memories must be unique")

        conditions: list[tuple[str, tuple[MemoryBundle, ...]]] = [
            ("full", tuple(by_id[memory_id] for memory_id in selected))
        ]
        for memory_id in selected:
            conditions.append(
                (
                    f"delete:{memory_id}",
                    tuple(by_id[item] for item in selected if item != memory_id),
                )
            )
        for memory_id in addition_memory_ids:
            active = selected if memory_id in selected else selected + (memory_id,)
            conditions.append(
                (f"add:{memory_id}", tuple(by_id[item] for item in active))
            )
        if pair_memory_ids:
            first, second = pair_memory_ids
            conditions.extend(
                [
                    (f"pair:{first}", (by_id[first],)),
                    (f"pair:{second}", (by_id[second],)),
                    (f"pair:{first}+{second}", (by_id[first], by_id[second])),
                ]
            )

        def execute(condition: str, bundles: tuple[MemoryBundle, ...], repeat_index: int):
            result: ReaderResult = self.reader.answer(task, bundles)
            f1 = (
                self.f1_scorer(result.answer, reference_answer)
                if self.f1_scorer and reference_answer is not None
                else None
            )
            judge = (
                self.judge_scorer(task.raw_question, reference_answer, result.answer)
                if self.judge_scorer and reference_answer is not None
                else None
            )
            return InterventionResult(
                condition=condition,
                repeat_index=repeat_index,
                active_memory_ids=tuple(bundle.memory_id for bundle in bundles),
                answer=result.answer,
                cited_memory_ids=result.cited_memory_ids,
                f1=f1,
                judge=judge,
                raw_response=result.raw_response,
            )

        results = []
        for condition, bundles in conditions:
            results.extend(
                repeat_call(
                    lambda repeat_index, c=condition, b=bundles: execute(
                        c, b, repeat_index
                    ),
                    repeats,
                )
            )
        return tuple(results)
