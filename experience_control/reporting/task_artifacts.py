from __future__ import annotations

import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Mapping


def safe_task_name(task_id: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "_", task_id).strip("._")
    if not value:
        raise ValueError("task_id cannot be represented as a safe directory name")
    return value


def atomic_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, delete=False
    ) as output:
        json.dump(value, output, ensure_ascii=False, indent=2, sort_keys=True)
        output.write("\n")
        temporary = Path(output.name)
    os.replace(temporary, path)


def atomic_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, delete=False
    ) as output:
        output.write(value.rstrip() + "\n")
        temporary = Path(output.name)
    os.replace(temporary, path)


def write_task_artifacts(
    root: Path,
    *,
    task_id: str,
    artifacts: Mapping[str, object],
) -> Path:
    task_root = root / "tasks" / safe_task_name(task_id)
    for relative, value in artifacts.items():
        path = task_root / relative
        if isinstance(value, str) and path.suffix in {".md", ".txt"}:
            atomic_text(path, value)
        else:
            atomic_json(path, value)
    return task_root


__all__ = ["atomic_json", "atomic_text", "safe_task_name", "write_task_artifacts"]
