from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from experience_control.core.models import CandidatePool


class CandidatePoolStore:
    @staticmethod
    def _canonical(pool: CandidatePool) -> str:
        return json.dumps(
            pool.to_dict(), ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )

    def freeze(self, path: str | Path, pool: CandidatePool) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = self._canonical(pool)
        if target.exists():
            existing = target.read_text(encoding="utf-8")
            if existing != payload:
                raise FileExistsError(f"candidate pool is already frozen: {target}")
            return target

        with NamedTemporaryFile(
            "w", encoding="utf-8", dir=target.parent, delete=False
        ) as tmp:
            tmp.write(payload)
            temp_path = Path(tmp.name)
        os.replace(temp_path, target)
        return target

    def load(self, path: str | Path) -> CandidatePool:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
        return CandidatePool.from_dict(value)
