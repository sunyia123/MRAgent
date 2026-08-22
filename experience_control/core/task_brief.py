from __future__ import annotations

import hashlib

from experience_control.core.models import TaskBrief


def build_task_brief(
    question: str, *, temporal_anchor: str | None = None
) -> TaskBrief:
    """Build an online-only task brief from the question and optional date."""
    return TaskBrief(
        task_id=hashlib.sha256(question.encode("utf-8")).hexdigest()[:16],
        objective=question,
        known_information=(),
        unresolved_requirements=("依据所选历史记忆回答当前问题。",),
        exclusions=("未提供的事实。",),
        temporal_anchor=temporal_anchor,
        raw_question=question,
    )
