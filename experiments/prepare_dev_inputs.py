from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapters.datasets.locomo import LoCoMoAdapter
from adapters.datasets.longmemeval import LongMemEvalAdapter


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_manifest(path: Path, expected_dataset: str) -> dict[str, Any]:
    manifest = _read_json(path)
    if (
        manifest.get("dataset") != expected_dataset
        or manifest.get("split") != "development"
        or manifest.get("status") != "frozen"
        or manifest.get("freeze_boundary", {}).get("development_only") is not True
    ):
        raise ValueError("input preparation requires the frozen development manifest")
    ids = manifest.get("ids")
    if not isinstance(ids, list) or not ids or len(ids) != len(set(ids)):
        raise ValueError("development manifest must contain unique non-empty ids")
    return manifest


def _verify_source(root: Path, manifest: dict[str, Any]) -> Path:
    source = root / manifest["source"]["path"]
    if _sha256(source) != manifest["source"]["sha256"]:
        raise ValueError(f"official source hash does not match manifest: {source}")
    return source


def _write_immutable(path: Path, value: Any) -> None:
    serialized = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_text(encoding="utf-8") != serialized:
            raise FileExistsError(f"refusing to overwrite frozen dev input: {path}")
        return
    path.write_text(serialized, encoding="utf-8", newline="\n")


def _ordered_subset(records: list[dict], id_field: str, ids: set[str]) -> list[dict]:
    subset = [record for record in records if record.get(id_field) in ids]
    actual = {str(record[id_field]) for record in subset}
    if actual != ids:
        raise ValueError(f"official source is missing manifest IDs: {sorted(ids - actual)}")
    return subset


def prepare_development_inputs(
    *,
    root: Path,
    longmemeval_manifest_path: Path,
    locomo_manifest_path: Path,
    output_dir: Path,
) -> dict[str, Any]:
    lm_manifest = _load_manifest(longmemeval_manifest_path, "LongMemEval")
    locomo_manifest = _load_manifest(locomo_manifest_path, "LoCoMo")
    lm_source = _verify_source(root, lm_manifest)
    locomo_source = _verify_source(root, locomo_manifest)

    lm_ids = set(lm_manifest["ids"])
    locomo_ids = set(locomo_manifest["ids"])
    lm_records = _ordered_subset(_read_json(lm_source), "question_id", lm_ids)
    locomo_records = _ordered_subset(_read_json(locomo_source), "sample_id", locomo_ids)

    lm_adapter = LongMemEvalAdapter(lm_source, turn_policy="full")
    lm_online = [asdict(task) for task in lm_adapter.online_tasks(lm_ids)]
    lm_eval = lm_adapter.eval_labels(lm_ids)
    locomo_adapter = LoCoMoAdapter(locomo_source)
    locomo_online = [
        asdict(task)
        for task in locomo_adapter.online_tasks()
        if task.conversation_id in locomo_ids
    ]
    locomo_eval_all = locomo_adapter.eval_labels()
    locomo_eval = {
        task_id: labels
        for task_id, labels in locomo_eval_all.items()
        if task_id.split(":", 1)[0] in locomo_ids
    }

    outputs = {
        "longmemeval_upstream": output_dir / "longmemeval_dev60_upstream.json",
        "longmemeval_online": output_dir / "longmemeval_dev60_online.json",
        "longmemeval_eval": output_dir / "longmemeval_dev60_eval.json",
        "locomo_upstream": output_dir / "locomo_dev2_upstream.json",
        "locomo_online": output_dir / "locomo_dev2_online.json",
        "locomo_eval": output_dir / "locomo_dev2_eval.json",
    }
    payloads = {
        "longmemeval_upstream": lm_records,
        "longmemeval_online": lm_online,
        "longmemeval_eval": lm_eval,
        "locomo_upstream": locomo_records,
        "locomo_online": locomo_online,
        "locomo_eval": locomo_eval,
    }
    for name, path in outputs.items():
        _write_immutable(path, payloads[name])

    return {
        "status": "frozen",
        "longmemeval": {
            "manifest_count": len(lm_ids),
            "online_task_count": len(lm_online),
            "eval_task_count": len(lm_eval),
        },
        "locomo": {
            "manifest_count": len(locomo_ids),
            "online_task_count": len(locomo_online),
            "eval_task_count": len(locomo_eval),
        },
        "outputs": {name: str(path) for name, path in outputs.items()},
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Freeze P3 development online/eval/upstream inputs without model calls."
    )
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument(
        "--longmemeval-manifest",
        type=Path,
        default=Path("manifests/longmemeval_dev_60.json"),
    )
    parser.add_argument(
        "--locomo-manifest",
        type=Path,
        default=Path("manifests/locomo_dev.json"),
    )
    parser.add_argument(
        "--output-dir", type=Path, default=Path("runs/p3/input")
    )
    args = parser.parse_args()
    result = prepare_development_inputs(
        root=args.root.resolve(),
        longmemeval_manifest_path=args.longmemeval_manifest,
        locomo_manifest_path=args.locomo_manifest,
        output_dir=args.output_dir,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
