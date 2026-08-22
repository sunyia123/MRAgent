import pytest

from experiments.run_p3_preprocess import _assert_online_only, _units


def test_preprocess_rejects_eval_only_fields_recursively():
    with pytest.raises(ValueError, match="forbidden online field"):
        _assert_online_only([{"sessions": [{"official_evidence": ["D1:1"]}]}])


def test_longmemeval_units_are_exactly_manifest_ids():
    manifest = {"ids": ["a", "b"]}
    tasks = [
        {"task_id": "b", "sessions": []},
        {"task_id": "a", "sessions": []},
        {"task_id": "main-test", "sessions": []},
    ]
    assert [unit_id for unit_id, _ in _units("longmemeval", manifest, tasks)] == [
        "a",
        "b",
    ]
