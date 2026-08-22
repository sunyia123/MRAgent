from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from eval.evaluation import f1_score
from experience_control.evaluation.judge_runner import JudgeResult


def answer_f1(predicted_answer: str, reference_answer: str) -> float:
    return float(f1_score(predicted_answer, reference_answer))


def evidence_recall(predicted_ids: Iterable[str], reference_ids: Iterable[str]) -> float | None:
    predicted = set(predicted_ids)
    reference = set(reference_ids)
    if not reference:
        return None
    return len(predicted & reference) / len(reference)


@dataclass(frozen=True)
class TaskMetrics:
    task_id: str
    answer_f1: float
    judge_correct: bool | None
    session_evidence_recall: float | None
    turn_evidence_recall: float | None


def compute_task_metrics(
    *,
    task_id: str,
    predicted_answer: str,
    reference_answer: str,
    judge_result: JudgeResult | None = None,
    predicted_session_ids: Iterable[str] = (),
    reference_session_ids: Iterable[str] = (),
    predicted_turn_ids: Iterable[str] = (),
    reference_turn_ids: Iterable[str] = (),
) -> TaskMetrics:
    if judge_result is not None and judge_result.task_id != task_id:
        raise ValueError("judge result belongs to a different task")
    return TaskMetrics(
        task_id=task_id,
        answer_f1=answer_f1(predicted_answer, reference_answer),
        judge_correct=None if judge_result is None else judge_result.correct,
        session_evidence_recall=evidence_recall(
            predicted_session_ids, reference_session_ids
        ),
        turn_evidence_recall=evidence_recall(predicted_turn_ids, reference_turn_ids),
    )
