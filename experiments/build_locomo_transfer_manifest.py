from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

from experiments.scientific_common import ROOT, canonical_hash, sha256_file


SEED = 20260822
MAX_CHAINS_PER_CONVERSATION = 12


def _normalized(value: object) -> str:
    return re.sub(r"\W+", "", str(value).casefold(), flags=re.UNICODE)


def _question_tokens(value: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", value.casefold()))


def _is_rewrite(left: str, right: str) -> bool:
    left_normalized = _normalized(left)
    right_normalized = _normalized(right)
    if left_normalized == right_normalized:
        return True
    left_tokens = _question_tokens(left)
    right_tokens = _question_tokens(right)
    union = left_tokens | right_tokens
    return bool(union) and len(left_tokens & right_tokens) / len(union) >= 0.8


def _rank(conversation_id: str, value: str) -> tuple[bytes, str]:
    material = f"{SEED}:locomo-transfer:{conversation_id}:{value}".encode("utf-8")
    return hashlib.sha256(material).digest(), value


def _question_id(conversation_id: str, index: int) -> str:
    return f"{conversation_id}:q{index + 1}"


def _evidence(qa: Mapping[str, Any]) -> frozenset[str]:
    return frozenset(str(value) for value in qa.get("evidence", ()) if value)


def _control_score(
    source_index: int,
    related_index: int,
    related: Mapping[str, Any],
    control_index: int,
    control: Mapping[str, Any],
) -> tuple[int, int, int, int]:
    return (
        0 if control.get("category") == related.get("category") else 1,
        abs(len(str(control["question"])) - len(str(related["question"]))),
        abs((control_index - source_index) - (related_index - source_index)),
        control_index,
    )


def _conversation_chains(record: Mapping[str, Any]) -> list[dict[str, Any]]:
    conversation_id = str(record["sample_id"])
    questions = list(record["qa"])
    candidates = []
    for source_index, source in enumerate(questions):
        source_evidence = _evidence(source)
        if not source_evidence:
            continue
        related_values = []
        for related_index in range(source_index + 1, len(questions)):
            related = questions[related_index]
            shared = source_evidence & _evidence(related)
            if (
                not shared
                or _normalized(source.get("answer"))
                == _normalized(related.get("answer"))
                or _is_rewrite(str(source["question"]), str(related["question"]))
            ):
                continue
            controls = [
                (control_index, control)
                for control_index, control in enumerate(questions)
                if control_index > source_index
                and control_index != related_index
                and not (source_evidence & _evidence(control))
                and not _is_rewrite(
                    str(source["question"]), str(control["question"])
                )
            ]
            if not controls:
                continue
            control_index, control = min(
                controls,
                key=lambda value: _control_score(
                    source_index,
                    related_index,
                    related,
                    value[0],
                    value[1],
                ),
            )
            related_values.append(
                {
                    "chain_id": (
                        f"{conversation_id}:q{source_index + 1}"
                        f"->q{related_index + 1}:control-q{control_index + 1}"
                    ),
                    "source_question_id": _question_id(
                        conversation_id, source_index
                    ),
                    "related_question_id": _question_id(
                        conversation_id, related_index
                    ),
                    "unrelated_question_id": _question_id(
                        conversation_id, control_index
                    ),
                    "source_order": source_index,
                    "related_order": related_index,
                    "unrelated_order": control_index,
                    "shared_evidence_turn_ids": sorted(shared),
                    "source_evidence_turn_ids": sorted(source_evidence),
                    "related_evidence_turn_ids": sorted(_evidence(related)),
                    "unrelated_evidence_turn_ids": sorted(_evidence(control)),
                    "source_category": source.get("category"),
                    "related_category": related.get("category"),
                    "unrelated_category": control.get("category"),
                    "source_answer_hash": hashlib.sha256(
                        _normalized(source.get("answer")).encode("utf-8")
                    ).hexdigest(),
                    "related_answer_hash": hashlib.sha256(
                        _normalized(related.get("answer")).encode("utf-8")
                    ).hexdigest(),
                    "question_fingerprint": canonical_hash(
                        {
                            "source": source["question"],
                            "related": related["question"],
                            "unrelated": control["question"],
                        }
                    ),
                }
            )
        if related_values:
            candidates.append(
                min(
                    related_values,
                    key=lambda value: _rank(conversation_id, value["chain_id"]),
                )
            )
    selected = sorted(
        candidates,
        key=lambda value: _rank(conversation_id, value["chain_id"]),
    )[:MAX_CHAINS_PER_CONVERSATION]
    selected = sorted(selected, key=lambda value: value["source_order"])
    for index, chain in enumerate(selected):
        chain["downstream_order"] = (
            ["related", "unrelated"]
            if index % 2 == 0
            else ["unrelated", "related"]
        )
    return selected


def _load_scope(path: Path, expected_split: str) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if (
        value.get("dataset") != "LoCoMo"
        or value.get("split") != expected_split
        or value.get("status") not in {"frozen", "frozen_unseen"}
    ):
        raise ValueError(f"invalid frozen LoCoMo {expected_split} manifest")
    return value


def build_manifest(
    *,
    source_path: Path,
    development_manifest_path: Path,
    test_manifest_path: Path,
    output_path: Path,
) -> Path:
    development = _load_scope(development_manifest_path, "development")
    test = _load_scope(test_manifest_path, "main_test")
    expected_hashes = {
        development["source"]["sha256"],
        test["source"]["sha256"],
    }
    if expected_hashes != {sha256_file(source_path)}:
        raise ValueError("LoCoMo source hash differs from frozen manifests")
    records = json.loads(source_path.read_text(encoding="utf-8"))
    allowed = set(development["ids"]) | set(test["ids"])
    by_id = {str(record["sample_id"]): record for record in records}
    if set(by_id) != allowed:
        raise ValueError("LoCoMo source conversations differ from frozen scopes")
    chains = {
        conversation_id: _conversation_chains(by_id[conversation_id])
        for conversation_id in development["ids"] + test["ids"]
    }
    if any(not values for values in chains.values()):
        missing = [key for key, values in chains.items() if not values]
        raise ValueError(f"no valid transfer chains for: {missing}")
    value = {
        "manifest_version": 1,
        "dataset": "LoCoMo",
        "split": "development_and_unseen_test_transfer",
        "status": "frozen_before_method_results",
        "source": {
            "path": str(source_path.resolve().relative_to(ROOT.resolve())).replace(
                "\\", "/"
            ),
            "sha256": sha256_file(source_path),
        },
        "source_manifests": [
            development_manifest_path.name,
            test_manifest_path.name,
        ],
        "selection": {
            "seed": SEED,
            "max_chains_per_conversation": MAX_CHAINS_PER_CONVERSATION,
            "related_rule": (
                "later question shares official evidence with source, has a "
                "different answer, and is not a direct rewrite"
            ),
            "unrelated_rule": (
                "does not share source evidence; minimize category, length, "
                "and sequence-position mismatch"
            ),
            "downstream_order": "alternate related-first and unrelated-first",
        },
        "development_conversations": list(development["ids"]),
        "unseen_test_conversations": list(test["ids"]),
        "chains": chains,
        "chain_counts": {key: len(values) for key, values in chains.items()},
    }
    payload = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    if output_path.exists() and output_path.read_text(encoding="utf-8") != payload:
        raise FileExistsError(f"refusing to overwrite frozen manifest: {output_path}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(payload, encoding="utf-8", newline="\n")
    return output_path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--source", type=Path, default=ROOT / "data" / "official" / "locomo10.json"
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "manifests" / "locomo_transfer_chains.json",
    )
    args = parser.parse_args()
    build_manifest(
        source_path=args.source,
        development_manifest_path=ROOT / "manifests" / "locomo_dev.json",
        test_manifest_path=ROOT / "manifests" / "locomo_test_8convs.json",
        output_path=args.output,
    )


if __name__ == "__main__":
    main()
