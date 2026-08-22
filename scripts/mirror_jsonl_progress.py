from __future__ import annotations

import argparse
import ctypes
import json
import time
from pathlib import Path


def _alive(process_id: int) -> bool:
    handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, process_id)
    if not handle:
        return False
    ctypes.windll.kernel32.CloseHandle(handle)
    return True


def _line_count(path: Path) -> int:
    if not path.is_file():
        return 0
    with path.open(encoding="utf-8") as stream:
        return sum(1 for line in stream if line.strip())


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Mirror live JSONL counts into marker directories for the progress hook."
    )
    parser.add_argument("manifest", type=Path)
    parser.add_argument("shadow_manifest", type=Path)
    args = parser.parse_args()
    source_path = args.manifest.resolve()
    shadow_path = args.shadow_manifest.resolve()
    source = json.loads(source_path.read_text(encoding="utf-8"))
    shadow_root = shadow_path.parent / "progress_shadow"
    shadow = {
        **source,
        "status_path": str((shadow_path.parent / "progress_status.json").resolve()),
        "stages": [],
    }
    line_stages: list[tuple[Path, Path, int]] = []
    for index, stage in enumerate(source["stages"]):
        if stage["kind"] == "jsonl_lines":
            marker_dir = shadow_root / f"stage_{index:02d}"
            marker_dir.mkdir(parents=True, exist_ok=True)
            line_stages.append((Path(stage["path"]), marker_dir, int(stage["total"])))
            shadow["stages"].append(
                {
                    **stage,
                    "kind": "file_count",
                    "path": str(marker_dir),
                    "pattern": "*.done",
                }
            )
        else:
            shadow["stages"].append(stage)
    shadow_path.write_text(
        json.dumps(shadow, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    process_id = int(source["process_ids"][0])
    while True:
        for jsonl_path, marker_dir, total in line_stages:
            for number in range(1, min(_line_count(jsonl_path), total) + 1):
                (marker_dir / f"{number:05d}.done").touch(exist_ok=True)
        if not _alive(process_id):
            break
        time.sleep(3)


if __name__ == "__main__":
    main()
