from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from fractions import Fraction
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_SEED = 20260822
LONGMEMEVAL_DEV_SIZE = 60
LONGMEMEVAL_TEST_SIZE = 440
LONGMEMEVAL_QUESTION_TYPES = (
    "multi-session",
    "temporal-reasoning",
    "knowledge-update",
    "single-session-user",
    "single-session-assistant",
    "single-session-preference",
)
REQUIRED_SEEN_LONGMEMEVAL_IDS = ("e47becba", "7161e7e2")
LOCOMO_DEV_IDS = ("conv-26", "conv-30")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _source_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return str(path.resolve())


def _allocate_largest_remainders(
    targets: dict[str, Fraction], total: int
) -> dict[str, int]:
    allocation = {name: int(value) for name, value in targets.items()}
    remaining = total - sum(allocation.values())
    if remaining < 0 or remaining > len(targets):
        raise ValueError("Largest-remainder allocation cannot meet the requested total")
    order = {name: index for index, name in enumerate(LONGMEMEVAL_QUESTION_TYPES)}
    ranked = sorted(
        targets,
        key=lambda name: (
            -(targets[name] - int(targets[name])),
            order[name],
        ),
    )
    for name in ranked[:remaining]:
        allocation[name] += 1
    return allocation


def _seeded_order(question_id: str) -> tuple[bytes, str]:
    value = f"{MANIFEST_SEED}:{question_id}".encode("utf-8")
    return hashlib.sha256(value).digest(), question_id


def _validate_longmemeval(rows: list[dict[str, Any]]) -> None:
    if len(rows) != LONGMEMEVAL_DEV_SIZE + LONGMEMEVAL_TEST_SIZE:
        raise ValueError("The official LongMemEval source must contain exactly 500 rows")
    ids = [row.get("question_id") for row in rows]
    if any(not isinstance(question_id, str) for question_id in ids):
        raise ValueError("Every LongMemEval row must have a string question_id")
    if len(set(ids)) != len(ids):
        raise ValueError("LongMemEval question_id values must be unique")
    question_types = {row.get("question_type") for row in rows}
    if question_types != set(LONGMEMEVAL_QUESTION_TYPES):
        raise ValueError("LongMemEval question_type values do not match the official schema")
    missing_seen = set(REQUIRED_SEEN_LONGMEMEVAL_IDS).difference(ids)
    if missing_seen:
        raise ValueError(f"Previously seen LongMemEval IDs are missing: {sorted(missing_seen)}")


def _longmemeval_split(
    rows: list[dict[str, Any]],
) -> tuple[list[str], list[str], dict[str, int], dict[str, int]]:
    _validate_longmemeval(rows)
    counts = Counter(row["question_type"] for row in rows)
    question_type_targets = {
        name: Fraction(LONGMEMEVAL_DEV_SIZE * counts[name], len(rows))
        for name in LONGMEMEVAL_QUESTION_TYPES
    }
    question_type_quotas = _allocate_largest_remainders(
        question_type_targets, LONGMEMEVAL_DEV_SIZE
    )

    abstention_counts = Counter(
        row["question_type"] for row in rows if row["question_id"].endswith("_abs")
    )
    abstention_target = round(
        LONGMEMEVAL_DEV_SIZE * sum(abstention_counts.values()) / len(rows)
    )
    abstention_targets = {
        name: Fraction(question_type_quotas[name] * abstention_counts[name], counts[name])
        for name in LONGMEMEVAL_QUESTION_TYPES
    }
    abstention_quotas = _allocate_largest_remainders(
        abstention_targets, abstention_target
    )

    required = set(REQUIRED_SEEN_LONGMEMEVAL_IDS)
    selected = set(required)
    for question_type in LONGMEMEVAL_QUESTION_TYPES:
        type_rows = [row for row in rows if row["question_type"] == question_type]
        selected_type_ids = {
            row["question_id"] for row in type_rows if row["question_id"] in selected
        }
        if len(selected_type_ids) > question_type_quotas[question_type]:
            raise ValueError(f"Required IDs exceed the {question_type} development quota")

        required_abstentions = sum(
            question_id.endswith("_abs") for question_id in selected_type_ids
        )
        abstentions_needed = abstention_quotas[question_type] - required_abstentions
        if abstentions_needed < 0:
            raise ValueError(
                f"Required IDs exceed the {question_type} abstention quota"
            )
        abstention_candidates = sorted(
            (
                row["question_id"]
                for row in type_rows
                if row["question_id"].endswith("_abs")
                and row["question_id"] not in selected
            ),
            key=_seeded_order,
        )
        if len(abstention_candidates) < abstentions_needed:
            raise ValueError(f"Not enough {question_type} abstention candidates")
        selected.update(abstention_candidates[:abstentions_needed])

        type_selected_count = sum(
            row["question_id"] in selected for row in type_rows
        )
        non_abstentions_needed = question_type_quotas[question_type] - type_selected_count
        non_abstention_candidates = sorted(
            (
                row["question_id"]
                for row in type_rows
                if not row["question_id"].endswith("_abs")
                and row["question_id"] not in selected
            ),
            key=_seeded_order,
        )
        if len(non_abstention_candidates) < non_abstentions_needed:
            raise ValueError(f"Not enough {question_type} non-abstention candidates")
        selected.update(non_abstention_candidates[:non_abstentions_needed])

    dev_ids = [row["question_id"] for row in rows if row["question_id"] in selected]
    test_ids = [
        row["question_id"] for row in rows if row["question_id"] not in selected
    ][:LONGMEMEVAL_TEST_SIZE]
    if len(dev_ids) != LONGMEMEVAL_DEV_SIZE or len(test_ids) != LONGMEMEVAL_TEST_SIZE:
        raise ValueError("LongMemEval split sizes do not match the frozen boundary")
    if set(dev_ids).intersection(test_ids):
        raise ValueError("LongMemEval development and test IDs overlap")
    return dev_ids, test_ids, question_type_quotas, abstention_quotas


def _validate_locomo(rows: list[dict[str, Any]]) -> list[str]:
    if len(rows) != 10:
        raise ValueError("The official LoCoMo source must contain exactly 10 conversations")
    ids = [row.get("sample_id") for row in rows]
    if any(not isinstance(sample_id, str) for sample_id in ids):
        raise ValueError("Every LoCoMo row must have a string sample_id")
    if len(set(ids)) != len(ids):
        raise ValueError("LoCoMo sample_id values must be unique")
    missing_dev = set(LOCOMO_DEV_IDS).difference(ids)
    if missing_dev:
        raise ValueError(f"Required LoCoMo development IDs are missing: {sorted(missing_dev)}")
    return ids


def _write_frozen_manifest(path: Path, payload: dict[str, Any]) -> None:
    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if path.exists():
        if path.read_text(encoding="utf-8") != serialized:
            raise FileExistsError(f"Refusing to overwrite frozen manifest: {path}")
        return
    path.write_text(serialized, encoding="utf-8", newline="\n")


def build_manifests(
    longmemeval_path: Path,
    locomo_path: Path,
    output_dir: Path,
) -> tuple[Path, Path, Path, Path]:
    longmemeval_rows = json.loads(longmemeval_path.read_text(encoding="utf-8"))
    locomo_rows = json.loads(locomo_path.read_text(encoding="utf-8"))
    if not isinstance(longmemeval_rows, list) or not isinstance(locomo_rows, list):
        raise ValueError("Official dataset roots must be JSON arrays")

    dev_ids, test_ids, type_quotas, abstention_quotas = _longmemeval_split(
        longmemeval_rows
    )
    locomo_ids = _validate_locomo(locomo_rows)
    locomo_dev_ids = [sample_id for sample_id in locomo_ids if sample_id in LOCOMO_DEV_IDS]
    locomo_test_ids = [
        sample_id for sample_id in locomo_ids if sample_id not in LOCOMO_DEV_IDS
    ]

    longmemeval_source = {
        "path": _source_path(longmemeval_path),
        "sha256": _sha256(longmemeval_path),
        "record_count": len(longmemeval_rows),
        "id_field": "question_id",
    }
    locomo_source = {
        "path": _source_path(locomo_path),
        "sha256": _sha256(locomo_path),
        "record_count": len(locomo_rows),
        "id_field": "sample_id",
    }

    longmemeval_dev = {
        "manifest_version": 1,
        "dataset": "LongMemEval",
        "split": "development",
        "status": "frozen",
        "source": longmemeval_source,
        "selection": {
            "seed": MANIFEST_SEED,
            "rule": (
                "Include all P0/P2 inspected IDs, allocate 60 slots by official "
                "question_type using largest remainders, retain the proportional "
                "_abs share, and rank eligible IDs by SHA-256(seed:question_id)."
            ),
            "required_seen_ids": list(REQUIRED_SEEN_LONGMEMEVAL_IDS),
            "question_type_quotas": type_quotas,
            "abstention_rule": "question_id ends with _abs",
            "abstention_quotas": abstention_quotas,
            "abstention_count": sum(abstention_quotas.values()),
            "output_order": "official source order",
        },
        "freeze_boundary": {
            "development_only": True,
            "allowed_for_prompt_and_threshold_tuning": True,
            "excluded_from_main_results": True,
        },
        "count": len(dev_ids),
        "ids": dev_ids,
    }
    longmemeval_test = {
        "manifest_version": 1,
        "dataset": "LongMemEval",
        "split": "main_test",
        "status": "frozen_unseen",
        "source": longmemeval_source,
        "selection": {
            "seed": MANIFEST_SEED,
            "rule": (
                "Take the first 440 records in official source order after excluding "
                "the frozen 60-ID development split; no content-based manual selection."
            ),
            "development_manifest": "manifests/longmemeval_dev_60.json",
            "content_inspected_for_selection": False,
            "output_order": "official source order",
        },
        "freeze_boundary": {
            "unseen_main_test": True,
            "allowed_for_prompt_or_threshold_tuning": False,
            "execution_requires_p3_human_acceptance": True,
        },
        "count": len(test_ids),
        "ids": test_ids,
    }
    locomo_dev = {
        "manifest_version": 1,
        "dataset": "LoCoMo",
        "split": "development",
        "status": "frozen",
        "source": locomo_source,
        "selection": {
            "seed": MANIFEST_SEED,
            "rule": "Use only the two conversations already inspected in P0/P2.",
            "required_seen_ids": list(LOCOMO_DEV_IDS),
            "output_order": "official source order",
        },
        "freeze_boundary": {
            "development_only": True,
            "allowed_for_prompt_and_threshold_tuning": True,
            "excluded_from_main_results": True,
        },
        "count": len(locomo_dev_ids),
        "ids": locomo_dev_ids,
    }
    locomo_test = {
        "manifest_version": 1,
        "dataset": "LoCoMo",
        "split": "main_test",
        "status": "frozen_unseen",
        "source": locomo_source,
        "selection": {
            "seed": MANIFEST_SEED,
            "rule": (
                "Use all eight official source-order conversations remaining after "
                "excluding conv-26 and conv-30; no content-based manual selection."
            ),
            "development_manifest": "manifests/locomo_dev.json",
            "content_inspected_for_selection": False,
            "output_order": "official source order",
        },
        "freeze_boundary": {
            "unseen_main_test": True,
            "allowed_for_prompt_or_threshold_tuning": False,
            "execution_requires_p3_human_acceptance": True,
        },
        "count": len(locomo_test_ids),
        "ids": locomo_test_ids,
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    paths = (
        output_dir / "longmemeval_dev_60.json",
        output_dir / "longmemeval_test_440.json",
        output_dir / "locomo_dev.json",
        output_dir / "locomo_test_8convs.json",
    )
    for path, payload in zip(
        paths,
        (longmemeval_dev, longmemeval_test, locomo_dev, locomo_test),
        strict=True,
    ):
        _write_frozen_manifest(path, payload)
    return paths


def main() -> None:
    parser = argparse.ArgumentParser(description="Freeze P3 development and unseen test IDs.")
    parser.add_argument(
        "--longmemeval",
        type=Path,
        default=ROOT / "data" / "official" / "longmemeval_s_cleaned.json",
    )
    parser.add_argument(
        "--locomo",
        type=Path,
        default=ROOT / "data" / "official" / "locomo10.json",
    )
    parser.add_argument("--output", type=Path, default=ROOT / "manifests")
    args = parser.parse_args()
    build_manifests(args.longmemeval, args.locomo, args.output)


if __name__ == "__main__":
    main()
