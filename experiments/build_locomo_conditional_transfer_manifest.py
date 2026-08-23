from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Mapping

from adapters.context.base import task_intent
from experiments.scientific_common import ROOT, canonical_hash, sha256_file


SEED = 20260822
MAX_CHAINS_PER_CONVERSATION = 8


def _normalize(value: object) -> str:
    return re.sub(r"\W+", "", str(value).casefold(), flags=re.UNICODE)


def _tokens(value: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", value.casefold()))


def _is_rewrite(left: str, right: str) -> bool:
    if _normalize(left) == _normalize(right):
        return True
    left_tokens, right_tokens = _tokens(left), _tokens(right)
    union = left_tokens | right_tokens
    return bool(union) and len(left_tokens & right_tokens) / len(union) >= 0.8


def _evidence(qa: Mapping[str, Any]) -> frozenset[str]:
    return frozenset(str(item) for item in qa.get("evidence", ()) if item)


def _context_signature(question: str) -> dict[str, str]:
    intent = task_intent(question)
    return {
        "task_intent": intent,
        "event_phase": "future" if intent == "future_plan" else "observed_history",
    }


def _rank(conversation_id: str, chain_id: str) -> tuple[bytes, str]:
    material = f"{SEED}:conditional-transfer:{conversation_id}:{chain_id}".encode("utf-8")
    return hashlib.sha256(material).digest(), chain_id


def _question_id(conversation_id: str, index: int) -> str:
    return f"{conversation_id}:q{index + 1}"


def _control_score(
    source_index: int,
    matched_index: int,
    matched: Mapping[str, Any],
    control_index: int,
    control: Mapping[str, Any],
) -> tuple[int, int, int, int]:
    return (
        0 if control.get("category") == matched.get("category") else 1,
        abs(len(str(control["question"])) - len(str(matched["question"]))),
        abs((control_index - source_index) - (matched_index - source_index)),
        control_index,
    )


def conversation_chains(record: Mapping[str, Any]) -> tuple[dict[str, Any], ...]:
    conversation_id = str(record["sample_id"])
    questions = list(record["qa"])
    candidates = []
    for source_index, source in enumerate(questions):
        source_evidence = _evidence(source)
        if not source_evidence:
            continue
        source_signature = _context_signature(str(source["question"]))
        matched_values = []
        mismatch_values = []
        for index in range(source_index + 1, len(questions)):
            target = questions[index]
            shared = source_evidence & _evidence(target)
            if (
                not shared
                or _normalize(source.get("answer")) == _normalize(target.get("answer"))
                or _is_rewrite(str(source["question"]), str(target["question"]))
            ):
                continue
            value = (index, target, shared)
            if _context_signature(str(target["question"])) == source_signature:
                matched_values.append(value)
            else:
                mismatch_values.append(value)
        for matched_index, matched, matched_shared in matched_values:
            mismatch = min(
                mismatch_values,
                key=lambda value: (
                    abs(value[0] - matched_index),
                    _rank(conversation_id, _question_id(conversation_id, value[0])),
                ),
                default=None,
            )
            if mismatch is None:
                continue
            mismatch_index, mismatch_qa, mismatch_shared = mismatch
            controls = [
                (index, qa)
                for index, qa in enumerate(questions)
                if index > source_index
                and index not in {matched_index, mismatch_index}
                and not (source_evidence & _evidence(qa))
                and _context_signature(str(qa["question"])) == source_signature
                and not _is_rewrite(str(source["question"]), str(qa["question"]))
            ]
            if not controls:
                continue
            unrelated_index, unrelated = min(
                controls,
                key=lambda value: _control_score(
                    source_index, matched_index, matched, value[0], value[1]
                ),
            )
            chain_id = (
                f"{conversation_id}:q{source_index + 1}->"
                f"matched-q{matched_index + 1}:mismatch-q{mismatch_index + 1}:"
                f"unrelated-q{unrelated_index + 1}"
            )
            candidates.append(
                {
                    "chain_id": chain_id,
                    "source_question_id": _question_id(conversation_id, source_index),
                    "matched_question_id": _question_id(conversation_id, matched_index),
                    "mismatched_question_id": _question_id(conversation_id, mismatch_index),
                    "unrelated_question_id": _question_id(conversation_id, unrelated_index),
                    "source_order": source_index,
                    "matched_order": matched_index,
                    "mismatched_order": mismatch_index,
                    "unrelated_order": unrelated_index,
                    "source_context": source_signature,
                    "matched_context": _context_signature(str(matched["question"])),
                    "mismatched_context": _context_signature(str(mismatch_qa["question"])),
                    "unrelated_context": _context_signature(str(unrelated["question"])),
                    "source_evidence_turn_ids": sorted(source_evidence),
                    "matched_shared_evidence_turn_ids": sorted(matched_shared),
                    "mismatched_shared_evidence_turn_ids": sorted(mismatch_shared),
                    "unrelated_evidence_turn_ids": sorted(_evidence(unrelated)),
                    "answer_hashes": {
                        name: hashlib.sha256(_normalize(qa.get("answer")).encode("utf-8")).hexdigest()
                        for name, qa in {
                            "source": source,
                            "matched": matched,
                            "mismatched": mismatch_qa,
                            "unrelated": unrelated,
                        }.items()
                    },
                    "question_fingerprint": canonical_hash(
                        {
                            "source": source["question"],
                            "matched": matched["question"],
                            "mismatched": mismatch_qa["question"],
                            "unrelated": unrelated["question"],
                        }
                    ),
                }
            )
    selected = sorted(
        candidates,
        key=lambda value: _rank(conversation_id, value["chain_id"]),
    )[:MAX_CHAINS_PER_CONVERSATION]
    return tuple(sorted(selected, key=lambda value: value["source_order"]))


def _load_scope(path: Path, split: str) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if (
        value.get("dataset") != "LoCoMo"
        or value.get("split") != split
        or value.get("status") not in {"frozen", "frozen_unseen"}
    ):
        raise ValueError(f"invalid frozen LoCoMo {split} manifest")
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
    source_hash = sha256_file(source_path)
    if {development["source"]["sha256"], test["source"]["sha256"]} != {source_hash}:
        raise ValueError("LoCoMo source hash differs from frozen scope manifests")
    records = json.loads(source_path.read_text(encoding="utf-8"))
    by_id = {str(record["sample_id"]): record for record in records}
    allowed = set(development["ids"]) | set(test["ids"])
    if set(by_id) != allowed:
        raise ValueError("LoCoMo source conversations differ from frozen scopes")
    chains = {
        conversation_id: list(conversation_chains(by_id[conversation_id]))
        for conversation_id in (*development["ids"], *test["ids"])
    }
    missing = [key for key, values in chains.items() if not values]
    if missing:
        raise ValueError(f"no context-matched/mismatched transfer chain for: {missing}")
    mechanism_subset = [
        chain["chain_id"]
        for conversation_id in development["ids"]
        for chain in chains[conversation_id][:2]
    ] + [
        chains[conversation_id][0]["chain_id"]
        for conversation_id in test["ids"]
    ]
    value = {
        "manifest_version": 2,
        "dataset": "LoCoMo",
        "split": "development_and_unseen_test_conditional_transfer",
        "status": "frozen_before_method_results",
        "source": {
            "path": str(source_path.resolve().relative_to(ROOT.resolve())).replace("\\", "/"),
            "sha256": source_hash,
        },
        "source_manifests": [development_manifest_path.name, test_manifest_path.name],
        "selection": {
            "seed": SEED,
            "max_chains_per_conversation": MAX_CHAINS_PER_CONVERSATION,
            "matched_rule": "shares source evidence, different answer, not a rewrite, same deterministic ContextState signature",
            "mismatched_rule": "shares source evidence, different answer, not a rewrite, different deterministic ContextState signature",
            "unrelated_rule": "does not share source evidence and is matched by context, category, length, and sequence position",
        },
        "mechanism_subset": {
            "selection_rule": "first two frozen chains per development conversation and first frozen chain per unseen test conversation in source manifest order; fixed before method results",
            "chain_ids": mechanism_subset,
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
    parser.add_argument("--source", type=Path, default=ROOT / "data" / "official" / "locomo10.json")
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "manifests" / "locomo_conditional_transfer_chains.json",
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
