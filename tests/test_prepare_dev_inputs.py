import hashlib
import json

import pytest

from experiments.freeze_candidate_pools import assert_online_only
from experiments.prepare_dev_inputs import prepare_development_inputs


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    return path


def _manifest(path, dataset, source_path, source_hash, ids):
    return _write(
        path,
        {
            "dataset": dataset,
            "split": "development",
            "status": "frozen",
            "source": {"path": source_path, "sha256": source_hash},
            "freeze_boundary": {"development_only": True},
            "ids": ids,
        },
    )


def test_prepare_dev_inputs_separates_online_and_eval_and_is_immutable(tmp_path):
    lm_source = _write(
        tmp_path / "data/lm.json",
        [
            {
                "question_id": "q-dev",
                "question": "When?",
                "answer": "Yesterday",
                "question_type": "temporal-reasoning",
                "question_date": "2024-01-02",
                "haystack_session_ids": ["session-a"],
                "haystack_dates": ["2024-01-01"],
                "haystack_sessions": [
                    [
                        {"role": "user", "content": "I visited.", "has_answer": True},
                        {"role": "assistant", "content": "Noted."},
                    ]
                ],
                "answer_session_ids": ["session-a"],
            },
            {"question_id": "q-test"},
        ],
    )
    locomo_source = _write(
        tmp_path / "data/locomo.json",
        [
            {
                "sample_id": "conv-26",
                "conversation": {
                    "session_1": [
                        {"speaker": "A", "dia_id": "D1:1", "text": "Fact"}
                    ],
                    "session_1_date_time": "2024-01-01",
                },
                "qa": [
                    {
                        "question": "What?",
                        "answer": "Fact",
                        "evidence": ["D1:1"],
                        "category": 1,
                    }
                ],
            },
            {"sample_id": "conv-test", "conversation": {}, "qa": []},
        ],
    )
    lm_hash = hashlib.sha256(lm_source.read_bytes()).hexdigest()
    locomo_hash = hashlib.sha256(locomo_source.read_bytes()).hexdigest()
    lm_manifest = _manifest(
        tmp_path / "lm_manifest.json", "LongMemEval", "data/lm.json", lm_hash, ["q-dev"]
    )
    locomo_manifest = _manifest(
        tmp_path / "locomo_manifest.json",
        "LoCoMo",
        "data/locomo.json",
        locomo_hash,
        ["conv-26"],
    )
    output = tmp_path / "out"

    result = prepare_development_inputs(
        root=tmp_path,
        longmemeval_manifest_path=lm_manifest,
        locomo_manifest_path=locomo_manifest,
        output_dir=output,
    )
    online = json.loads(
        (output / "longmemeval_dev60_online.json").read_text(encoding="utf-8")
    )
    labels = json.loads(
        (output / "longmemeval_dev60_eval.json").read_text(encoding="utf-8")
    )

    assert result["longmemeval"]["online_task_count"] == 1
    assert len(online[0]["sessions"][0]["turns"]) == 2
    assert_online_only(online)
    assert labels["q-dev"]["answer"] == "Yesterday"
    prepare_development_inputs(
        root=tmp_path,
        longmemeval_manifest_path=lm_manifest,
        locomo_manifest_path=locomo_manifest,
        output_dir=output,
    )

    labels["q-dev"]["answer"] = "changed"
    (output / "longmemeval_dev60_eval.json").write_text(
        json.dumps(labels), encoding="utf-8"
    )
    with pytest.raises(FileExistsError, match="refusing to overwrite"):
        prepare_development_inputs(
            root=tmp_path,
            longmemeval_manifest_path=lm_manifest,
            locomo_manifest_path=locomo_manifest,
            output_dir=output,
        )
