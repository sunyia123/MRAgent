from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from experience_control.reporting.contextual_longmemeval import _atomic_markdown


def record_change(
    report_path: Path,
    *,
    event_type: str,
    commit: str,
    config_hash: str | None,
    detail: str,
) -> Path:
    identity = json.dumps(
        {
            "event_type": event_type,
            "commit": commit,
            "config_hash": config_hash,
            "detail": detail,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    marker = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
    marker_line = f"<!-- change:{marker} -->"
    existing = report_path.read_text(encoding="utf-8") if report_path.exists() else ""
    if marker_line in existing:
        return report_path
    header = existing.rstrip() or "# 科研运行变更记录"
    entry = "\n".join(
        (
            marker_line,
            f"## {datetime.now(timezone.utc).isoformat()} — {event_type}",
            "",
            f"- Git commit：`{commit}`",
            f"- 配置哈希：`{config_hash or '尚未生成'}`",
            f"- 说明：{detail}",
        )
    )
    _atomic_markdown(report_path, f"{header}\n\n{entry}")
    return report_path


__all__ = ["record_change"]
