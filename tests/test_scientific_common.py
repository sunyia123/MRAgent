import json
from pathlib import Path

from experiments.scientific_common import append_jsonl


def test_append_jsonl_retries_a_transient_permission_error(tmp_path, monkeypatch):
    target = tmp_path / "results.jsonl"
    original_open = Path.open
    attempts = 0

    def flaky_open(path, *args, **kwargs):
        nonlocal attempts
        if path == target and args and args[0] == "a" and attempts == 0:
            attempts += 1
            raise PermissionError("temporary lock")
        attempts += 1
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", flaky_open)

    append_jsonl(target, {"task_id": "q1"})

    assert attempts == 2
    assert json.loads(target.read_text(encoding="utf-8")) == {"task_id": "q1"}
