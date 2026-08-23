from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from experience_control.context.builder import ContextBuilder
from experience_control.core.context import ContextState
from experience_control.core.models import OnlineTask


class ContextCache:
    """Content-addressed local cache for deterministic context adapters."""

    def __init__(self, root: str | Path):
        self.root = Path(root)

    @staticmethod
    def key(task_id: str, adapter_version: str, language: str) -> str:
        payload = json.dumps(
            {
                "task_id": task_id,
                "context_adapter_version": adapter_version,
                "language": language,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def get_or_build(
        self,
        task: OnlineTask,
        builder: ContextBuilder,
        *,
        language: str,
    ) -> tuple[ContextState, str, bool]:
        version = str(builder.adapter.version)
        key = self.key(task.task_id, version, language)
        path = self.root / f"{key}.json"
        if path.is_file():
            value = json.loads(path.read_text(encoding="utf-8"))
            context = ContextState(
                task_id=value["task_id"],
                domain=value["domain"],
                language=value["language"],
                temporal_anchor=value.get("temporal_anchor"),
                task_intent=value["task_intent"],
                target_entities=tuple(value.get("target_entities", ())),
                constraints=value.get("constraints", {}),
                environment_features=value.get("environment_features", {}),
                agent_features=value.get("agent_features", {}),
                context_version=value["context_version"],
            )
            return context, key, True
        context = builder.build(task)
        if context.language != language:
            from dataclasses import replace

            context = replace(context, language=language)
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, delete=False
        ) as output:
            json.dump(context.canonical_dict(), output, ensure_ascii=False, sort_keys=True)
            output.write("\n")
            temporary = Path(output.name)
        os.replace(temporary, path)
        return context, key, False


__all__ = ["ContextCache"]
