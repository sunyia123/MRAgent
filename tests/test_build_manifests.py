import json
from pathlib import Path

import pytest

from experiments.build_manifests import (
    LOCOMO_DEV_IDS,
    MANIFEST_SEED,
    REQUIRED_SEEN_LONGMEMEVAL_IDS,
    ROOT,
    _write_frozen_manifest,
    build_manifests,
)


MANIFEST_DIR = ROOT / "manifests"
MANIFEST_NAMES = (
    "longmemeval_dev_60.json",
    "longmemeval_test_440.json",
    "locomo_dev.json",
    "locomo_test_8convs.json",
)


def _load(name: str) -> dict:
    return json.loads((MANIFEST_DIR / name).read_text(encoding="utf-8"))


def test_frozen_manifests_have_expected_boundaries_and_no_overlap():
    lm_dev = _load("longmemeval_dev_60.json")
    lm_test = _load("longmemeval_test_440.json")
    locomo_dev = _load("locomo_dev.json")
    locomo_test = _load("locomo_test_8convs.json")

    assert lm_dev["selection"]["seed"] == MANIFEST_SEED
    assert lm_dev["count"] == len(lm_dev["ids"]) == 60
    assert lm_test["count"] == len(lm_test["ids"]) == 440
    assert len(set(lm_dev["ids"] + lm_test["ids"])) == 500
    assert not set(lm_dev["ids"]).intersection(lm_test["ids"])
    assert set(REQUIRED_SEEN_LONGMEMEVAL_IDS).issubset(lm_dev["ids"])
    assert sum(lm_dev["selection"]["question_type_quotas"].values()) == 60
    assert sum(question_id.endswith("_abs") for question_id in lm_dev["ids"]) == 4
    assert lm_test["selection"]["content_inspected_for_selection"] is False
    assert lm_test["freeze_boundary"]["execution_requires_p3_human_acceptance"] is True

    assert locomo_dev["count"] == len(locomo_dev["ids"]) == 2
    assert locomo_test["count"] == len(locomo_test["ids"]) == 8
    assert len(set(locomo_dev["ids"] + locomo_test["ids"])) == 10
    assert locomo_dev["ids"] == list(LOCOMO_DEV_IDS)
    assert not set(locomo_dev["ids"]).intersection(locomo_test["ids"])
    assert locomo_test["selection"]["content_inspected_for_selection"] is False
    assert locomo_test["freeze_boundary"]["execution_requires_p3_human_acceptance"] is True


def test_builder_reproduces_committed_manifests_byte_for_byte(tmp_path):
    generated = build_manifests(
        ROOT / "data" / "official" / "longmemeval_s_cleaned.json",
        ROOT / "data" / "official" / "locomo10.json",
        tmp_path,
    )

    assert [path.name for path in generated] == list(MANIFEST_NAMES)
    for name in MANIFEST_NAMES:
        assert (tmp_path / name).read_bytes() == (MANIFEST_DIR / name).read_bytes()


def test_frozen_manifest_writer_is_idempotent_but_refuses_changes(tmp_path):
    path = tmp_path / "manifest.json"
    _write_frozen_manifest(path, {"status": "frozen", "ids": ["q1"]})
    original = path.read_bytes()

    _write_frozen_manifest(path, {"status": "frozen", "ids": ["q1"]})
    assert path.read_bytes() == original
    with pytest.raises(FileExistsError, match="Refusing to overwrite frozen manifest"):
        _write_frozen_manifest(path, {"status": "frozen", "ids": ["q2"]})
