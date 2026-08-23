from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from typing import Any, Generic, Literal, Mapping, TypeVar, cast

from experience_control.core.models import MemoryBundle, TaskBrief
from experience_control.core.protocols import MarkdownChatModel


SelectionAction = Literal["纳入", "待组合", "替换", "排除"]


class MarkdownParseError(ValueError):
    """A natural-language model response did not satisfy its role contract."""


class MarkdownParseFailure(RuntimeError):
    def __init__(self, attempts: Sequence[str], errors: Sequence[str]):
        super().__init__(
            f"Markdown response remained invalid after {len(attempts)} attempt(s): "
            f"{errors[-1]}"
        )
        self.raw_attempts = tuple(attempts)
        self.parse_errors = tuple(errors)


@dataclass(frozen=True)
class SelectionDecision:
    candidate_id: str
    action: SelectionAction
    continue_checking: bool
    reason: str
    information_gain: str
    missing_information: str
    replacement_target_id: str | None
    raw_markdown: str
    raw_attempts: tuple[str, ...]

    @property
    def model_call_count(self) -> int:
        return len(self.raw_attempts)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "SelectionDecision":
        return cls(
            candidate_id=str(value["candidate_id"]),
            action=cast(SelectionAction, value["action"]),
            continue_checking=bool(value["continue_checking"]),
            reason=str(value["reason"]),
            information_gain=str(value["information_gain"]),
            missing_information=str(value["missing_information"]),
            replacement_target_id=value.get("replacement_target_id"),
            raw_markdown=str(value["raw_markdown"]),
            raw_attempts=tuple(value.get("raw_attempts", ())),
        )


@dataclass(frozen=True)
class PairDecision:
    candidate_ids: tuple[str, str]
    include_together: bool
    continue_checking: bool
    reason: str
    resolved_information: str
    missing_information: str
    raw_markdown: str
    raw_attempts: tuple[str, ...]

    @property
    def model_call_count(self) -> int:
        return len(self.raw_attempts)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "PairDecision":
        return cls(
            candidate_ids=tuple(value["candidate_ids"]),  # type: ignore[arg-type]
            include_together=bool(value["include_together"]),
            continue_checking=bool(value["continue_checking"]),
            reason=str(value["reason"]),
            resolved_information=str(value["resolved_information"]),
            missing_information=str(value["missing_information"]),
            raw_markdown=str(value["raw_markdown"]),
            raw_attempts=tuple(value.get("raw_attempts", ())),
        )


@dataclass(frozen=True)
class PairResolutionRun:
    triggered: bool
    trigger_reason: str
    decisions: tuple[PairDecision, ...]

    @property
    def model_call_count(self) -> int:
        return sum(decision.model_call_count for decision in self.decisions)

    def to_dict(self) -> dict[str, Any]:
        return {
            "triggered": self.triggered,
            "trigger_reason": self.trigger_reason,
            "decisions": [decision.to_dict() for decision in self.decisions],
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "PairResolutionRun":
        return cls(
            triggered=bool(value["triggered"]),
            trigger_reason=str(value["trigger_reason"]),
            decisions=tuple(
                PairDecision.from_dict(item) for item in value.get("decisions", ())
            ),
        )


@dataclass(frozen=True)
class ReplacementRecord:
    removed_memory_id: str
    added_memory_id: str
    reason: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ReplacementRecord":
        return cls(
            removed_memory_id=str(value["removed_memory_id"]),
            added_memory_id=str(value["added_memory_id"]),
            reason=str(value["reason"]),
        )


@dataclass(frozen=True)
class SelectionStep:
    candidate_id: str
    task_brief: TaskBrief
    decision: SelectionDecision
    selected_before: tuple[str, ...]
    selected_after: tuple[str, ...]
    applied_action: str
    application_note: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "task_brief": self.task_brief.to_dict(),
            "decision": self.decision.to_dict(),
            "selected_before": list(self.selected_before),
            "selected_after": list(self.selected_after),
            "applied_action": self.applied_action,
            "application_note": self.application_note,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "SelectionStep":
        return cls(
            candidate_id=str(value["candidate_id"]),
            task_brief=TaskBrief.from_dict(value["task_brief"]),
            decision=SelectionDecision.from_dict(value["decision"]),
            selected_before=tuple(value.get("selected_before", ())),
            selected_after=tuple(value.get("selected_after", ())),
            applied_action=str(value["applied_action"]),
            application_note=str(value["application_note"]),
        )


@dataclass(frozen=True)
class SelectionRun:
    task_id: str
    mode: str
    final_task_brief: TaskBrief
    selected_bundles: tuple[MemoryBundle, ...]
    pending_candidate_ids: tuple[str, ...]
    excluded_reasons: tuple[tuple[str, str], ...]
    replacements: tuple[ReplacementRecord, ...]
    steps: tuple[SelectionStep, ...]
    pair_run: PairResolutionRun
    selected_token_count: int
    model_call_count: int
    pair_check_count: int
    stop_reason: str
    candidate_pool_digest: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "mode": self.mode,
            "final_task_brief": self.final_task_brief.to_dict(),
            "selected_bundles": [bundle.to_dict() for bundle in self.selected_bundles],
            "pending_candidate_ids": list(self.pending_candidate_ids),
            "excluded_reasons": [list(item) for item in self.excluded_reasons],
            "replacements": [item.to_dict() for item in self.replacements],
            "steps": [step.to_dict() for step in self.steps],
            "pair_run": self.pair_run.to_dict(),
            "selected_token_count": self.selected_token_count,
            "model_call_count": self.model_call_count,
            "pair_check_count": self.pair_check_count,
            "stop_reason": self.stop_reason,
            "candidate_pool_digest": self.candidate_pool_digest,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "SelectionRun":
        return cls(
            task_id=str(value["task_id"]),
            mode=str(value["mode"]),
            final_task_brief=TaskBrief.from_dict(value["final_task_brief"]),
            selected_bundles=tuple(
                MemoryBundle.from_dict(item)
                for item in value.get("selected_bundles", ())
            ),
            pending_candidate_ids=tuple(value.get("pending_candidate_ids", ())),
            excluded_reasons=tuple(
                (str(item[0]), str(item[1]))
                for item in value.get("excluded_reasons", ())
            ),
            replacements=tuple(
                ReplacementRecord.from_dict(item)
                for item in value.get("replacements", ())
            ),
            steps=tuple(
                SelectionStep.from_dict(item) for item in value.get("steps", ())
            ),
            pair_run=PairResolutionRun.from_dict(value["pair_run"]),
            selected_token_count=int(value["selected_token_count"]),
            model_call_count=int(value["model_call_count"]),
            pair_check_count=int(value["pair_check_count"]),
            stop_reason=str(value["stop_reason"]),
            candidate_pool_digest=str(value["candidate_pool_digest"]),
        )


ParsedT = TypeVar("ParsedT")


@dataclass(frozen=True)
class ParsedMarkdown(Generic[ParsedT]):
    value: ParsedT
    raw_attempts: tuple[str, ...]


def call_markdown_with_parse_retries(
    model: MarkdownChatModel,
    *,
    system_prompt: str,
    user_prompt: str,
    parser: Callable[[str], ParsedT],
    temperature: float,
    max_retries: int = 2,
    max_attempts: int | None = None,
    retry_instruction: Callable[[Exception], str] | None = None,
) -> ParsedMarkdown[ParsedT]:
    """Call a Markdown role, retrying only contract parsing failures."""
    if not 0 <= max_retries <= 2:
        raise ValueError("max_retries must be between 0 and 2")
    allowed_attempts = max_retries + 1
    if max_attempts is not None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        allowed_attempts = min(allowed_attempts, max_attempts)

    attempts: list[str] = []
    errors: list[str] = []
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    for _ in range(allowed_attempts):
        raw = model.chat_markdown(messages, temperature=temperature)
        attempts.append(raw)
        try:
            return ParsedMarkdown(parser(raw), tuple(attempts))
        except MarkdownParseError as exc:
            errors.append(str(exc))
            repair_message = (
                retry_instruction(exc)
                if retry_instruction is not None
                else (
                    "上一条输出无法按约定读取："
                    f"{exc}\n请修正格式，只重新输出要求的中文 Markdown 字段。"
                )
            )
            messages.extend(
                [
                    {"role": "assistant", "content": raw},
                    {
                        "role": "user",
                        "content": repair_message,
                    },
                ]
            )
    raise MarkdownParseFailure(attempts, errors)
