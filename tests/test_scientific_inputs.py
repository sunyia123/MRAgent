import hashlib
import json

import pytest

from experiments import prepare_longmemeval_scientific_inputs as inputs
from experiments import scientific_common as common


def _manifest(source, *, split="development", count=1):
    boundary = (
        {"development_only": True}
        if split == "development"
        else {
            "unseen_main_test": True,
            "allowed_for_prompt_or_threshold_tuning": False,
        }
    )
    return {
        "dataset": "LongMemEval",
        "split": split,
        "status": "frozen" if split == "development" else "frozen_unseen",
        "source": {
            "path": str(source),
            "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        },
        "freeze_boundary": boundary,
        "count": count,
        "ids": ["q1"],
    }


def test_online_boundary_rejects_nested_evaluation_fields():
    with pytest.raises(ValueError, match="forbidden online field"):
        common.assert_online_only(
            {"sessions": ({"turns": ({"gold_answer": "x"},)},)}
        )


def test_prepare_writes_separate_immutable_online_and_evaluation(tmp_path, monkeypatch):
    source = tmp_path / "official.json"
    source.write_text("[]", encoding="utf-8")
    manifest = _manifest(source)
    root = tmp_path / "inputs"
    monkeypatch.setattr(inputs, "load_manifest", lambda split: (manifest, tmp_path / "manifest.json", "dev60"))
    monkeypatch.setattr(inputs, "scientific_input_root", lambda manifest, split: root)
    monkeypatch.setattr(inputs, "ROOT", tmp_path)

    class Adapter:
        def __init__(self, path, *, turn_policy):
            assert turn_policy == "full"

        def online_tasks(self, ids):
            from experience_control.core.models import OnlineTask

            return [OnlineTask("q1", "q1", "where?", None, ())]

        def eval_labels(self, ids):
            return {"q1": {"answer": "there", "question_type": "single"}}

    monkeypatch.setattr(inputs, "LongMemEvalAdapter", Adapter)

    assert inputs.prepare("development") == root
    online_text = (root / "online.json").read_text(encoding="utf-8")
    assert "answer" not in online_text
    assert json.loads((root / "evaluation.json").read_text(encoding="utf-8"))["q1"]["answer"] == "there"

    (root / "online.json").write_text("[]\n", encoding="utf-8")
    with pytest.raises(FileExistsError, match="refusing to overwrite"):
        inputs.prepare("development")
