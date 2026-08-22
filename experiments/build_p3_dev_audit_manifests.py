from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from experiments.build_manifests import MANIFEST_SEED, ROOT, _sha256, _write_frozen_manifest


AUDIT_QUOTAS = {
    "multi-session": 8,
    "temporal-reasoning": 4,
    "knowledge-update": 4,
    "other": 4,
}


def _load_frozen_dev(path: Path, dataset: str) -> dict[str, Any]:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if (
        manifest.get("dataset") != dataset
        or manifest.get("split") != "development"
        or manifest.get("status") != "frozen"
        or manifest.get("freeze_boundary", {}).get("development_only") is not True
    ):
        raise ValueError("audit manifests require a frozen development source manifest")
    return manifest


def _rank(value: str) -> tuple[bytes, str]:
    material = f"{MANIFEST_SEED}:p3-audit:{value}".encode("utf-8")
    return hashlib.sha256(material).digest(), value


def build_p3_dev_audit_manifests(
    *,
    longmemeval_path: Path,
    locomo_path: Path,
    longmemeval_dev_manifest_path: Path,
    locomo_dev_manifest_path: Path,
    output_dir: Path,
) -> tuple[Path, Path]:
    lm_dev = _load_frozen_dev(longmemeval_dev_manifest_path, "LongMemEval")
    locomo_dev = _load_frozen_dev(locomo_dev_manifest_path, "LoCoMo")
    if _sha256(longmemeval_path) != lm_dev["source"]["sha256"]:
        raise ValueError("LongMemEval source hash differs from the frozen manifest")
    if _sha256(locomo_path) != locomo_dev["source"]["sha256"]:
        raise ValueError("LoCoMo source hash differs from the frozen manifest")

    dev_ids = set(lm_dev["ids"])
    lm_rows = [
        row
        for row in json.loads(longmemeval_path.read_text(encoding="utf-8"))
        if row["question_id"] in dev_ids and not row["question_id"].endswith("_abs")
    ]
    selected: set[str] = set()
    for group, quota in AUDIT_QUOTAS.items():
        candidates = [
            row["question_id"]
            for row in lm_rows
            if (
                row["question_type"] == group
                if group != "other"
                else row["question_type"]
                not in {"multi-session", "temporal-reasoning", "knowledge-update"}
            )
        ]
        candidates = sorted(candidates, key=_rank)
        if len(candidates) < quota:
            raise ValueError(f"not enough development tasks for audit group {group}")
        selected.update(candidates[:quota])
    audit_ids = [
        row["question_id"]
        for row in json.loads(longmemeval_path.read_text(encoding="utf-8"))
        if row["question_id"] in selected
    ]
    if len(audit_ids) != 20:
        raise ValueError("LongMemEval development audit must contain exactly 20 IDs")

    locomo_dev_ids = set(locomo_dev["ids"])
    locomo_rows = [
        row
        for row in json.loads(locomo_path.read_text(encoding="utf-8"))
        if row["sample_id"] in locomo_dev_ids
    ]
    question_order = {
        row["sample_id"]: [
            f"{row['sample_id']}:q{index}"
            for index, _ in enumerate(row["qa"], start=1)
        ]
        for row in locomo_rows
    }
    if set(question_order) != locomo_dev_ids:
        raise ValueError("LoCoMo question order does not cover both dev conversations")

    audit_manifest = {
        "manifest_version": 1,
        "dataset": "LongMemEval",
        "split": "development_audit",
        "status": "frozen",
        "source_manifest": "manifests/longmemeval_dev_60.json",
        "selection": {
            "seed": MANIFEST_SEED,
            "rule": (
                "Select answerable development tasks by SHA-256(seed:p3-audit:id) "
                "with fixed 8/4/4/4 group quotas; never inspect main-test content."
            ),
            "quotas": AUDIT_QUOTAS,
            "output_order": "official source order",
        },
        "freeze_boundary": {
            "development_only": True,
            "excluded_from_main_results": True,
        },
        "count": len(audit_ids),
        "ids": audit_ids,
    }
    order_manifest = {
        "manifest_version": 1,
        "dataset": "LoCoMo",
        "split": "development_question_order",
        "status": "frozen",
        "source_manifest": "manifests/locomo_dev.json",
        "selection": {
            "rule": "Preserve each official conversation's QA array order exactly."
        },
        "freeze_boundary": {
            "development_only": True,
            "excluded_from_main_results": True,
        },
        "conversation_count": len(question_order),
        "question_count": sum(len(ids) for ids in question_order.values()),
        "question_order": question_order,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    audit_path = output_dir / "longmemeval_dev_audit_20.json"
    order_path = output_dir / "locomo_dev_question_order.json"
    _write_frozen_manifest(audit_path, audit_manifest)
    _write_frozen_manifest(order_path, order_manifest)
    return audit_path, order_path


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Freeze P3-only LongMemEval audit IDs and LoCoMo dev question order."
    )
    parser.add_argument(
        "--longmemeval",
        type=Path,
        default=ROOT / "data/official/longmemeval_s_cleaned.json",
    )
    parser.add_argument(
        "--locomo", type=Path, default=ROOT / "data/official/locomo10.json"
    )
    parser.add_argument("--output", type=Path, default=ROOT / "manifests")
    args = parser.parse_args()
    build_p3_dev_audit_manifests(
        longmemeval_path=args.longmemeval,
        locomo_path=args.locomo,
        longmemeval_dev_manifest_path=args.output / "longmemeval_dev_60.json",
        locomo_dev_manifest_path=args.output / "locomo_dev.json",
        output_dir=args.output,
    )


if __name__ == "__main__":
    main()
