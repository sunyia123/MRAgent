import json

from experiments.build_manifests import ROOT
from experiments.build_p3_dev_audit_manifests import (
    AUDIT_QUOTAS,
    build_p3_dev_audit_manifests,
)


MANIFEST_DIR = ROOT / "manifests"


def test_p3_dev_audit_manifests_are_frozen_inside_development_split(tmp_path):
    generated = build_p3_dev_audit_manifests(
        longmemeval_path=ROOT / "data/official/longmemeval_s_cleaned.json",
        locomo_path=ROOT / "data/official/locomo10.json",
        longmemeval_dev_manifest_path=MANIFEST_DIR / "longmemeval_dev_60.json",
        locomo_dev_manifest_path=MANIFEST_DIR / "locomo_dev.json",
        output_dir=tmp_path,
    )
    audit = json.loads(generated[0].read_text(encoding="utf-8"))
    order = json.loads(generated[1].read_text(encoding="utf-8"))
    dev = json.loads(
        (MANIFEST_DIR / "longmemeval_dev_60.json").read_text(encoding="utf-8")
    )

    assert audit["count"] == len(audit["ids"]) == 20
    assert audit["selection"]["quotas"] == AUDIT_QUOTAS
    assert set(audit["ids"]).issubset(dev["ids"])
    assert all(not task_id.endswith("_abs") for task_id in audit["ids"])
    assert set(order["question_order"]) == {"conv-26", "conv-30"}
    assert order["question_count"] == 304


def test_builder_reproduces_committed_p3_dev_audit_manifests(tmp_path):
    generated = build_p3_dev_audit_manifests(
        longmemeval_path=ROOT / "data/official/longmemeval_s_cleaned.json",
        locomo_path=ROOT / "data/official/locomo10.json",
        longmemeval_dev_manifest_path=MANIFEST_DIR / "longmemeval_dev_60.json",
        locomo_dev_manifest_path=MANIFEST_DIR / "locomo_dev.json",
        output_dir=tmp_path,
    )

    for path in generated:
        assert path.read_bytes() == (MANIFEST_DIR / path.name).read_bytes()
