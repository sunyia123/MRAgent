from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Sequence

from experience_control.audit.intervention_runner import InterventionRunner
from experience_control.core.models import CandidatePool, TaskBrief


def load_development_manifest(path: str | Path) -> dict:
    manifest = json.loads(Path(path).read_text(encoding="utf-8"))
    boundary = manifest.get("freeze_boundary", {})
    if (
        manifest.get("split") not in {"development", "development_audit"}
        or boundary.get("development_only") is not True
    ):
        raise ValueError("intervention audits require a development-only manifest")
    return manifest


def run_development_intervention_audit(
    *,
    manifest_path: str | Path,
    output_path: str | Path,
    runner: InterventionRunner,
    task: TaskBrief,
    pool: CandidatePool,
    selected_memory_ids: Sequence[str],
    manifest_id: str | None = None,
    reference_answer: str | None = None,
    addition_memory_ids: Sequence[str] = (),
    pair_memory_ids: tuple[str, str] | None = None,
    repeats: int = 1,
) -> int:
    manifest = load_development_manifest(manifest_path)
    frozen_id = task.task_id if manifest_id is None else manifest_id
    if frozen_id not in manifest.get("ids", ()):
        raise ValueError("task is outside the frozen development manifest")
    results = runner.run(
        task,
        pool,
        selected_memory_ids,
        reference_answer=reference_answer,
        addition_memory_ids=addition_memory_ids,
        pair_memory_ids=pair_memory_ids,
        repeats=repeats,
    )
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as output:
        for result in results:
            output.write(
                json.dumps(
                    {
                        "task_id": task.task_id,
                        "manifest_id": frozen_id,
                        **asdict(result),
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
    return len(results)
