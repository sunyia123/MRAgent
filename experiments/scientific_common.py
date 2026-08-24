from __future__ import annotations

import hashlib
import json
import subprocess
import time
from pathlib import Path
from typing import Any, Mapping

from experience_control.core.models import OnlineTask


ROOT = Path(__file__).resolve().parents[1]
MODEL_ID = "deepseek-ai/DeepSeek-V4-Flash"
EMBEDDING_MODEL_ID = "BAAI/bge-m3"
TEMPERATURE = 0.1
SCIENTIFIC_PROTOCOL = "longmemeval-nested-v1"

FORBIDDEN_ONLINE_KEYS = {
    "answer",
    "answer_session_ids",
    "category",
    "evidence",
    "gold",
    "judge",
    "question_type",
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical_hash(value: object) -> str:
    payload = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def assert_online_only(value: object, path: str = "online") -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            normalized = str(key).casefold().replace("-", "_")
            if normalized in FORBIDDEN_ONLINE_KEYS or any(
                token in normalized
                for token in ("answer", "evidence", "judge", "gold")
            ):
                raise ValueError(f"forbidden online field at {path}: {key}")
            assert_online_only(child, f"{path}.{key}")
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            assert_online_only(child, f"{path}[{index}]")


def append_jsonl(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(dict(value), ensure_ascii=False, sort_keys=True) + "\n"
    for attempt in range(3):
        try:
            with path.open("a", encoding="utf-8", newline="\n") as output:
                output.write(line)
                output.flush()
            return
        except PermissionError:
            if attempt == 2:
                raise
            time.sleep(0.1 * (attempt + 1))


def jsonl_rows(path: Path) -> tuple[dict[str, Any], ...]:
    if not path.exists():
        return ()
    return tuple(
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    )


def git_commit(*, require_clean: bool = True) -> str:
    if require_clean:
        allowed_reports = {
            "reports/LongMemEval_经验选择结果.md",
            "reports/LongMemEval_贡献复盘结果.md",
            "reports/LoCoMo_反馈更新结果.md",
            "reports/跨数据集研究结论.md",
            "reports/LongMemEval_集合选择结果.md",
            "reports/LongMemEval_集合贡献验证.md",
            "reports/LoCoMo_反馈更新与选择性迁移.md",
            "reports/跨数据集结论.md",
            "reports/LongMemEval_任务环境条件化集合选择.md",
            "reports/LongMemEval_任务环境条件化集合选择_MVP.md",
            "reports/LongMemEval_任务环境集合选择_开发确认.md",
            "reports/LongMemEval_成员归因删除重放.md",
            "reports/LongMemEval_成员归因定义修正与复核.md",
            "reports/LongMemEval_成员关系归因开发实验.md",
            "reports/LongMemEval_成员关系归因与消融.md",
            "reports/LoCoMo_条件化使用规则与迁移.md",
            "reports/跨数据集消融与结论.md",
            "reports/LongMemEval_任务环境条件化经验集合选择_正式结果.md",
            "reports/LongMemEval_经验成员关系归因与受控重放_正式结果.md",
            "reports/LoCoMo_条件化经验使用规则与选择性迁移_正式结果.md",
            "reports/跨数据集方法与消融总结.md",
            "reports/API成本与上下文压缩总结.md",
            "reports/典型案例与失败类型.md",
        }
        commands = (
            ["git", "-c", "core.quotePath=false", "diff", "--name-only"],
            [
                "git",
                "-c",
                "core.quotePath=false",
                "diff",
                "--cached",
                "--name-only",
            ],
            [
                "git",
                "-c",
                "core.quotePath=false",
                "ls-files",
                "--others",
                "--exclude-standard",
            ],
        )
        changed = {
            name.replace("\\", "/")
            for command in commands
            for name in subprocess.run(
                command,
                cwd=ROOT,
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
            ).stdout.splitlines()
            if name.strip()
        }
        unexpected = {
            name
            for name in changed.difference(allowed_reports)
            if not name.startswith("reports/live/")
        }
        if unexpected:
            raise RuntimeError("scientific experiments require a clean committed worktree")
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def load_manifest(split: str) -> tuple[dict[str, Any], Path, str]:
    scopes = {
        "development": ("longmemeval_dev_60.json", 60, "dev60"),
        "main_test": ("longmemeval_test_440.json", 440, "test440"),
    }
    if split not in scopes:
        raise ValueError("split must be development or main_test")
    name, count, output_name = scopes[split]
    path = ROOT / "manifests" / name
    manifest = json.loads(path.read_text(encoding="utf-8"))
    boundary = manifest.get("freeze_boundary", {})
    if manifest.get("dataset") != "LongMemEval" or manifest.get("split") != split:
        raise ValueError(f"invalid LongMemEval {split} manifest")
    if split == "development":
        valid = manifest.get("status") == "frozen" and boundary.get(
            "development_only"
        ) is True
    else:
        valid = (
            manifest.get("status") == "frozen_unseen"
            and boundary.get("unseen_main_test") is True
            and boundary.get("allowed_for_prompt_or_threshold_tuning") is False
        )
    if not valid or manifest.get("count") != count or len(manifest.get("ids", ())) != count:
        raise ValueError(f"invalid frozen LongMemEval {output_name} boundary")
    return manifest, path, output_name


def scientific_input_root(manifest: Mapping[str, Any], split: str) -> Path:
    source_hash = str(manifest["source"]["sha256"])
    return ROOT / "runs" / "scientific" / "inputs" / "longmemeval" / source_hash / split


def scientific_output_root(commit: str, output_name: str) -> Path:
    return ROOT / "runs" / "scientific" / "longmemeval" / commit / output_name


def longmemeval_formal_output_root(commit: str, output_name: str) -> Path:
    return ROOT / "runs" / "scientific" / "longmemeval_formal" / commit / output_name


def relation_attribution_output_root(commit: str) -> Path:
    return ROOT / "runs" / "scientific" / "relation_attribution" / commit / "test120"


def to_online_task(value: Mapping[str, Any]) -> OnlineTask:
    assert_online_only(value)
    return OnlineTask(
        task_id=str(value["task_id"]),
        conversation_id=str(value["conversation_id"]),
        question=str(value["question"]),
        temporal_anchor=value.get("temporal_anchor"),
        sessions=tuple(value.get("sessions", ())),
    )
