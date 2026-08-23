from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from time import perf_counter


@dataclass(frozen=True)
class MarkdownCallResult:
    """Markdown response plus usage returned by the model provider."""

    content: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    retries: int = 0
    cost_cny: float | None = None

    def __post_init__(self) -> None:
        if self.retries < 0:
            raise ValueError("retries cannot be negative")
        if self.prompt_tokens is not None and self.prompt_tokens < 0:
            raise ValueError("prompt_tokens cannot be negative")
        if self.completion_tokens is not None and self.completion_tokens < 0:
            raise ValueError("completion_tokens cannot be negative")
        if self.cost_cny is not None and self.cost_cny < 0:
            raise ValueError("cost_cny cannot be negative")


@dataclass(frozen=True)
class UsageRecord:
    task_id: str
    role: str
    request_count: int
    prompt_tokens: int | None
    completion_tokens: int | None
    retries: int
    latency_seconds: float
    evidence_target: str | None = None
    cost_cny: float | None = None

    def __post_init__(self) -> None:
        if not self.task_id or not self.role:
            raise ValueError("task_id and role must be non-empty")
        if self.request_count < 1:
            raise ValueError("request_count must be at least one")
        if self.retries < 0 or self.retries >= self.request_count:
            raise ValueError("retries must be smaller than request_count")
        if self.latency_seconds < 0:
            raise ValueError("latency_seconds cannot be negative")
        if self.prompt_tokens is not None and self.prompt_tokens < 0:
            raise ValueError("prompt_tokens cannot be negative")
        if self.completion_tokens is not None and self.completion_tokens < 0:
            raise ValueError("completion_tokens cannot be negative")
        if self.cost_cny is not None and self.cost_cny < 0:
            raise ValueError("cost_cny cannot be negative")

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict) -> "UsageRecord":
        return cls(
            task_id=str(value["task_id"]),
            role=str(value["role"]),
            request_count=int(value["request_count"]),
            prompt_tokens=(
                None
                if value.get("prompt_tokens") is None
                else int(value["prompt_tokens"])
            ),
            completion_tokens=(
                None
                if value.get("completion_tokens") is None
                else int(value["completion_tokens"])
            ),
            retries=int(value["retries"]),
            latency_seconds=float(value["latency_seconds"]),
            evidence_target=(
                None
                if value.get("evidence_target") is None
                else str(value["evidence_target"])
            ),
            cost_cny=(
                None if value.get("cost_cny") is None else float(value["cost_cny"])
            ),
        )


@dataclass(frozen=True)
class RoleUsageSummary:
    role: str
    request_count: int
    prompt_tokens: int | None
    completion_tokens: int | None
    retries: int
    latency_seconds: float
    cost_cny: float | None


class UsageRecorder:
    """Append-only role usage log that never estimates missing token counts."""

    def __init__(self, path: str | Path):
        self.path = Path(path)

    def record(self, record: UsageRecord) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as output:
            output.write(json.dumps(record.to_dict(), ensure_ascii=False) + "\n")

    def records(self) -> tuple[UsageRecord, ...]:
        if not self.path.exists():
            return ()
        return tuple(
            UsageRecord.from_dict(json.loads(line))
            for line in self.path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        )

    def summarize(self) -> dict[str, RoleUsageSummary]:
        by_role: dict[str, list[UsageRecord]] = {}
        for record in self.records():
            by_role.setdefault(record.role, []).append(record)

        summaries = {}
        for role, records in by_role.items():
            prompt_values = [record.prompt_tokens for record in records]
            completion_values = [record.completion_tokens for record in records]
            cost_values = [record.cost_cny for record in records]
            summaries[role] = RoleUsageSummary(
                role=role,
                request_count=sum(record.request_count for record in records),
                prompt_tokens=(
                    None
                    if any(value is None for value in prompt_values)
                    else sum(value for value in prompt_values if value is not None)
                ),
                completion_tokens=(
                    None
                    if any(value is None for value in completion_values)
                    else sum(value for value in completion_values if value is not None)
                ),
                retries=sum(record.retries for record in records),
                latency_seconds=sum(record.latency_seconds for record in records),
                cost_cny=(
                    None
                    if any(value is None for value in cost_values)
                    else sum(value for value in cost_values if value is not None)
                ),
            )
        return summaries


class RoleTrackedMarkdownModel:
    """Record one role-scoped usage row for every provider call."""

    def __init__(
        self,
        model,
        *,
        task_id: str,
        role: str,
        usage_recorder: UsageRecorder,
        evidence_target: str | None = None,
    ):
        if not task_id or not role:
            raise ValueError("task_id and role must be non-empty")
        self.model = model
        self.task_id = task_id
        self.role = role
        self.usage_recorder = usage_recorder
        self.evidence_target = evidence_target

    def chat_markdown(
        self, messages: list[dict[str, str]], *, temperature: float
    ) -> str:
        started_at = perf_counter()
        try:
            response = self.model.chat_markdown(messages, temperature=temperature)
        except Exception:
            provider_usage = None
            consume_usage = getattr(self.model, "consume_markdown_usage", None)
            if callable(consume_usage):
                provider_usage = consume_usage()
            provider_usage = provider_usage or {}
            retries = int(provider_usage.get("retries", 0))
            self.usage_recorder.record(
                UsageRecord(
                    task_id=self.task_id,
                    role=self.role,
                    request_count=retries + 1,
                    prompt_tokens=provider_usage.get("prompt_tokens"),
                    completion_tokens=provider_usage.get("completion_tokens"),
                    retries=retries,
                    latency_seconds=perf_counter() - started_at,
                    evidence_target=self.evidence_target,
                    cost_cny=provider_usage.get("cost_cny"),
                )
            )
            raise
        latency_seconds = perf_counter() - started_at

        if isinstance(response, MarkdownCallResult):
            content = response.content
            prompt_tokens = response.prompt_tokens
            completion_tokens = response.completion_tokens
            retries = response.retries
            cost_cny = response.cost_cny
        else:
            content = response
            provider_usage = None
            consume_usage = getattr(self.model, "consume_markdown_usage", None)
            if callable(consume_usage):
                provider_usage = consume_usage()
            provider_usage = provider_usage or {}
            prompt_tokens = provider_usage.get("prompt_tokens")
            completion_tokens = provider_usage.get("completion_tokens")
            retries = int(provider_usage.get("retries", 0))
            cost_cny = provider_usage.get("cost_cny")

        if not isinstance(content, str):
            raise TypeError("chat_markdown must return str or MarkdownCallResult")
        self.usage_recorder.record(
            UsageRecord(
                task_id=self.task_id,
                role=self.role,
                request_count=retries + 1,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                retries=retries,
                latency_seconds=latency_seconds,
                evidence_target=self.evidence_target,
                cost_cny=cost_cny,
            )
        )
        return content
