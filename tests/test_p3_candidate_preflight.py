import json
import subprocess
import sys
from pathlib import Path

import pytest

from experiments.candidate_quality import (
    analyze_candidate_quality,
    write_immutable_report,
)
from experiments.freeze_candidate_pools import (
    assert_online_only,
    freeze_candidate_pools,
)


def _write(path: Path, value: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    return path


def _manifest(tmp_path: Path, *, split: str = "development") -> Path:
    return _write(
        tmp_path / "dev.json",
        {
            "dataset": "LoCoMo",
            "split": split,
            "status": "frozen",
            "ids": ["conv-26"],
        },
    )


def _online(tmp_path: Path, extra: dict | None = None) -> Path:
    task = {
        "task_id": "conv-26:q1",
        "conversation_id": "conv-26",
        "question": "When did Caroline go to the group?",
        "temporal_anchor": None,
        "sessions": [
            {
                "session_id": "session-1",
                "session_index": 1,
                "turns": [
                    {"turn_id": "D1:3", "role": "Caroline", "content": "I went."}
                ],
            }
        ],
    }
    if extra:
        task.update(extra)
    return _write(tmp_path / "online.json", [task])


def _bundle(memory_id: str, turn_id: str, embedding: float, fusion: float) -> dict:
    return {
        "memory_id": memory_id,
        "title": memory_id,
        "summary": "summary",
        "timestamp": None,
        "source_session_ids": [turn_id.split(":", 1)[0]],
        "source_turn_ids": [turn_id],
        "source_texts": ["source"],
        "retrieval_scores": {"embedding": embedding, "fusion": fusion},
        "usage_notes": [],
        "relations": [],
        "metadata": {},
    }


def _generated(tmp_path: Path, candidates: list[dict], *, candidate_k: int = 2) -> Path:
    directory = tmp_path / "generated"
    _write(
        directory / "conv-26-q1.json",
        {
            "online_task_id": "conv-26:q1",
            "task_id": "pool-hash",
            "candidate_k": candidate_k,
            "retrieval_policy": "mragent-fixed-fusion-v1",
            "source_commit": "7441506d",
            "candidates": candidates,
        },
    )
    return directory


@pytest.mark.parametrize(
    "field", ["gold", "official_evidence", "turn_evidence", "question_type", "category", "Judge_Result"]
)
def test_online_boundary_recursively_rejects_eval_fields(field):
    with pytest.raises(ValueError, match="forbidden online field"):
        assert_online_only({"nested": [{field: "hidden"}]})


def test_freezer_rejects_test_partition_and_eval_contaminated_online_task(tmp_path):
    generated = _generated(tmp_path, [_bundle("M-1", "D2:1", 0.8, 2.0)])
    with pytest.raises(ValueError, match="partition=test"):
        freeze_candidate_pools(
            _manifest(tmp_path, split="main_test"),
            _online(tmp_path),
            generated,
            tmp_path / "frozen",
        )
    with pytest.raises(ValueError, match="forbidden online field"):
        freeze_candidate_pools(
            _manifest(tmp_path),
            _online(tmp_path, {"gold_answer": "7 May"}),
            generated,
            tmp_path / "frozen",
        )


def test_freezer_is_offline_immutable_and_refuses_different_content(tmp_path):
    candidates = [
        _bundle("M-1", "D2:1", 0.9, 3.0),
        _bundle("M-2", "D3:1", 0.8, 2.0),
        _bundle("M-target", "D1:3", 0.2, 1.0),
    ]
    manifest = _manifest(tmp_path)
    online = _online(tmp_path)
    generated = _generated(tmp_path, candidates)
    result = freeze_candidate_pools(
        manifest, online, generated, tmp_path / "frozen", candidate_k=2
    )
    frozen_path = Path(result["tasks"][0]["frozen_path"])
    original = frozen_path.read_bytes()
    freeze_candidate_pools(manifest, online, generated, tmp_path / "frozen", candidate_k=2)
    assert frozen_path.read_bytes() == original
    assert len(json.loads(original)["candidates"]) == 2

    changed = json.loads((generated / "conv-26-q1.json").read_text(encoding="utf-8"))
    changed["candidates"][0]["summary"] = "changed"
    _write(generated / "conv-26-q1.json", changed)
    with pytest.raises(FileExistsError, match="already frozen"):
        freeze_candidate_pools(
            manifest, online, generated, tmp_path / "frozen", candidate_k=2
        )


def test_quality_metrics_and_locomo_ranking_failure_are_eval_only(tmp_path):
    candidates = [
        _bundle("M-1", "D2:1", 0.9, 3.0),
        _bundle("M-duplicate", "D2:1", 0.8, 2.0),
    ] + [
        _bundle(f"M-filler-{rank}", f"D{rank + 1}:1", 0.7, 2.0 - rank / 100)
        for rank in range(3, 28)
    ] + [
        _bundle("M-target", "D1:3", 0.2, 1.0)
    ] + [
        _bundle(f"M-tail-{rank}", f"D{rank + 1}:1", 0.1, 0.5)
        for rank in range(29, 347)
    ]
    manifest = _manifest(tmp_path)
    online = _online(tmp_path)
    generated = _generated(tmp_path, candidates)
    frozen_dir = tmp_path / "frozen"
    freeze_candidate_pools(manifest, online, generated, frozen_dir, candidate_k=12)
    eval_path = _write(
        tmp_path / "eval.json",
        {
            "conv-26:q1": {
                "answer": "7 May 2023",
                "evidence": ["D1:3"],
                "category": 2,
                "judge_result": "not for online use",
            }
        },
    )

    report = analyze_candidate_quality(
        manifest,
        online,
        frozen_dir,
        eval_path,
        generated_pool_dir=generated,
    )
    task = report["tasks"][0]
    assert report["aggregate"]["hit_at_k"] == 0.0
    assert report["aggregate"]["turn_recall"] == 0.0
    assert report["aggregate"]["session_recall"] == 0.0
    assert report["aggregate"]["complete_evidence_coverage"] == 0.0
    assert task["bundle_duplicate_rate"] == pytest.approx(1 / 12)
    assert task["recoverable_task"] is False
    assert task["miss_classification"] == {
        "stage": "ranking_failure",
        "reason": "rewrite and aggregation succeeded, but target fusion rank exceeds candidate_k",
        "rewrite": "success",
        "aggregation": "success",
        "fusion_rank": 28,
        "ranked_candidate_count": 346,
        "candidate_k": 12,
    }
    serialized = json.dumps(report)
    assert "7 May 2023" not in serialized
    assert "judge_result" not in serialized


def test_quality_marks_candidate_space_recoverable_beyond_similarity_top4(tmp_path):
    candidates = [
        _bundle(f"M-{index}", f"D{index}:1", 1.0 - index / 10, 9.0 - index)
        for index in range(1, 5)
    ] + [_bundle("M-target", "D1:3", 0.1, 0.5)]
    manifest = _manifest(tmp_path)
    online = _online(tmp_path)
    generated = _generated(tmp_path, candidates, candidate_k=5)
    frozen_dir = tmp_path / "frozen"
    freeze_candidate_pools(manifest, online, generated, frozen_dir)
    eval_path = _write(tmp_path / "eval.json", {"conv-26:q1": {"evidence": ["D1:3"]}})

    task = analyze_candidate_quality(
        manifest, online, frozen_dir, eval_path, generated_pool_dir=generated
    )["tasks"][0]
    assert task["hit_at_k"] is True
    assert task["turn_recall"] == 1.0
    assert task["session_recall"] == 1.0
    assert task["complete_evidence_coverage"] is True
    assert task["similarity_hit"] is False
    assert task["recoverable_task"] is True


def test_similarity_top4_uses_full_generated_pool_not_frozen_fusion_cutoff(tmp_path):
    candidates = [
        _bundle(f"M-fusion-{index}", f"D{index + 1}:1", 0.1, 9.0 - index)
        for index in range(12)
    ] + [_bundle("M-target", "D1:3", 1.0, 0.1)]
    manifest = _manifest(tmp_path)
    online = _online(tmp_path)
    generated = _generated(tmp_path, candidates, candidate_k=13)
    frozen_dir = tmp_path / "frozen"
    freeze_candidate_pools(
        manifest, online, generated, frozen_dir, candidate_k=12
    )
    eval_path = _write(
        tmp_path / "eval.json", {"conv-26:q1": {"evidence": ["D1:3"]}}
    )

    task = analyze_candidate_quality(
        manifest,
        online,
        frozen_dir,
        eval_path,
        generated_pool_dir=generated,
    )["tasks"][0]

    assert task["hit_at_k"] is False
    assert task["similarity_hit"] is True
    assert task["recoverable_task"] is False


def test_quality_report_writer_is_immutable(tmp_path):
    path = tmp_path / "report.json"
    write_immutable_report(path, {"hit_at_k": 1.0})
    write_immutable_report(path, {"hit_at_k": 1.0})
    with pytest.raises(FileExistsError, match="refusing to overwrite"):
        write_immutable_report(path, {"hit_at_k": 0.0})


@pytest.mark.parametrize(
    "script", ["experiments/freeze_candidate_pools.py", "experiments/candidate_quality.py"]
)
def test_preflight_entrypoints_resolve_repo_imports(script):
    root = Path(__file__).resolve().parents[1]
    completed = subprocess.run(
        [sys.executable, script, "--help"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
