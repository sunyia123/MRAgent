from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

from experience_control.core.models import CandidatePool, TaskBrief


def candidate_pool_digest(pool: CandidatePool) -> str:
    payload = json.dumps(
        pool.to_dict(), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


@dataclass(frozen=True)
class SelectionRunContext:
    task_brief: TaskBrief
    candidate_pool: CandidatePool
    pool_digest: str = field(init=False)

    def __post_init__(self) -> None:
        if self.task_brief.task_id != self.candidate_pool.task_id:
            raise ValueError("task brief and candidate pool must have the same task_id")
        memory_ids = [
            candidate.memory_id for candidate in self.candidate_pool.candidates
        ]
        if len(memory_ids) != len(set(memory_ids)):
            raise ValueError("frozen candidate pool contains duplicate memory IDs")
        object.__setattr__(self, "pool_digest", candidate_pool_digest(self.candidate_pool))

    def assert_pool_unchanged(self) -> None:
        if candidate_pool_digest(self.candidate_pool) != self.pool_digest:
            raise RuntimeError("frozen candidate pool was modified during selection")

