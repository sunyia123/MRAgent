from __future__ import annotations

import re
from collections.abc import Sequence

from experience_control.core.context import ContextState
from experience_control.core.models import MemoryBundle, ReaderResult, TaskBrief
from experience_control.core.protocols import MarkdownChatModel
from experience_control.prompts.contracts import build_prompt_contract
from experience_control.prompts.locale import markdown_repair_instruction
from experience_control.rendering.memory_card import render_memory_card
from experience_control.rendering.reader_prompt import render_reader_prompt


_FIELD = re.compile(r"^(答案|使用的记忆|依据)\s*[：:]\s*(.*)$", re.MULTILINE)
_CONTEXTUAL_FIELDS = {
    "zh-CN": re.compile(
        r"^(答案|使用的经验 ID|依据)\s*[：:]\s*(.*)$", re.MULTILINE
    ),
    "en-US": re.compile(
        r"^(Answer|Used experience IDs|Rationale)\s*:\s*(.*)$", re.MULTILINE
    ),
}
CONTEXTUAL_READER_PROMPT_VERSION = "contextual-fixed-reader-v2"


class FixedReader:
    def __init__(
        self,
        model: MarkdownChatModel,
        *,
        temperature: float = 0.1,
        max_retries: int = 2,
    ):
        if not 0 <= max_retries <= 2:
            raise ValueError("max_retries must be between 0 and 2")
        self.model = model
        self.temperature = temperature
        self.max_retries = max_retries

    @staticmethod
    def render_messages(
        task: TaskBrief,
        bundles: Sequence[MemoryBundle],
        *,
        context: ContextState | None = None,
    ) -> list[dict[str, str]]:
        if context is None:
            return [
                {
                    "role": "system",
                    "content": (
                        "你是固定 Reader。只能使用给出的历史记忆回答；"
                        "不得推测未提供的信息，并严格使用要求的 Markdown 字段。"
                    ),
                },
                {"role": "user", "content": render_reader_prompt(task, bundles)},
            ]
        if task.task_id.split(":")[-1] != context.task_id.split(":")[-1]:
            raise ValueError("task and Reader context IDs do not match")
        locale = context.language
        constraints = {
            "temporal_anchor": context.temporal_anchor,
            **dict(context.constraints),
            **{
                f"environment.{key}": value
                for key, value in context.environment_features.items()
            },
            **{
                f"agent.{key}": value
                for key, value in context.agent_features.items()
            },
        }
        visible_constraints = "\n".join(
            f"- {key}: {value}"
            for key, value in constraints.items()
            if value is not None
        ) or ("- 无" if locale == "zh-CN" else "- None")
        experiences = "\n\n".join(
            render_memory_card(bundle, locale=locale) for bundle in bundles
        ) or ("未选择经验。" if locale == "zh-CN" else "No experience selected.")
        contract = build_prompt_contract(
            "reader",
            locale=locale,
            values={
                "question": task.raw_question,
                "constraints": visible_constraints,
                "experiences": experiences,
            },
        )
        return [
            {"role": "system", "content": contract.system_prompt},
            {"role": "user", "content": contract.user_prompt},
        ]

    @staticmethod
    def _parse(response: str, allowed_ids: set[str]) -> ReaderResult:
        fields = {name: value.strip() for name, value in _FIELD.findall(response)}
        if "答案" not in fields:
            raise ValueError("reader response is missing the 答案 field")
        raw_ids = re.split(r"[,，、\s]+", fields.get("使用的记忆", ""))
        cited = tuple(
            memory_id
            for memory_id in raw_ids
            if memory_id and memory_id != "无" and memory_id in allowed_ids
        )
        return ReaderResult(
            answer=fields["答案"],
            cited_memory_ids=cited,
            rationale=fields.get("依据", ""),
            raw_response=response,
        )

    @staticmethod
    def _parse_contextual(
        response: str, allowed_ids: set[str], locale: str
    ) -> ReaderResult:
        names = {
            "zh-CN": {
                "answer": "答案",
                "ids": "使用的经验 ID",
                "rationale": "依据",
                "none": "无",
            },
            "en-US": {
                "answer": "Answer",
                "ids": "Used experience IDs",
                "rationale": "Rationale",
                "none": "None",
            },
        }[locale]
        fields = {
            name: value.strip()
            for name, value in _CONTEXTUAL_FIELDS[locale].findall(response)
        }
        if any(
            names[field] not in fields for field in ("answer", "ids", "rationale")
        ):
            raise ValueError("reader response is missing a required Markdown field")
        raw_ids = re.split(r"[,，、\s]+", fields.get(names["ids"], ""))
        cited_values = tuple(
            memory_id
            for memory_id in raw_ids
            if memory_id and memory_id != names["none"]
        )
        unknown = set(cited_values).difference(allowed_ids)
        if unknown:
            raise ValueError(
                f"reader cited experiences outside the final set: {sorted(unknown)}"
            )
        return ReaderResult(
            answer=fields[names["answer"]],
            cited_memory_ids=cited_values,
            rationale=fields[names["rationale"]],
            raw_response=response,
        )

    def answer(
        self,
        task: TaskBrief,
        bundles: Sequence[MemoryBundle],
        *,
        context: ContextState | None = None,
    ) -> ReaderResult:
        messages = self.render_messages(task, bundles, context=context)
        parser = (
            (lambda value, ids: self._parse(value, ids))
            if context is None
            else (lambda value, ids: self._parse_contextual(value, ids, context.language))
        )
        allowed_ids = {bundle.memory_id for bundle in bundles}
        last_error = ""
        for _ in range(self.max_retries + 1):
            response = self.model.chat_markdown(
                messages,
                temperature=self.temperature,
            )
            try:
                return parser(response, allowed_ids)
            except ValueError as error:
                last_error = str(error)
                messages.extend(
                    [
                        {"role": "assistant", "content": response},
                        {
                            "role": "user",
                            "content": (
                                markdown_repair_instruction(
                                    context.language, error
                                )
                                if context is not None
                                else (
                                    f"上次输出无法解析：{last_error}\n"
                                    "请只按原 Markdown 字段格式修正。"
                                )
                            ),
                        },
                    ]
                )
        raise ValueError(
            f"reader response failed after {self.max_retries + 1} attempts: "
            f"{last_error}"
        )


__all__ = ["CONTEXTUAL_READER_PROMPT_VERSION", "FixedReader"]
