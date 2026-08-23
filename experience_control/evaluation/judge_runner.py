from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from time import perf_counter
from typing import Protocol

from experience_control.evaluation.usage_recorder import (
    MarkdownCallResult,
    UsageRecord,
    UsageRecorder,
)


PROMPT_VERSION = "judge-markdown-v1"
_FIELD = re.compile(
    r"^\s*(?:[-*]\s*)?(?:\*\*)?(判定|理由|Verdict|Rationale)(?:\*\*)?\s*[：:]\s*(.*?)\s*$",
    re.MULTILINE,
)


class JudgeMarkdownModel(Protocol):
    def chat_markdown(
        self, messages: list[dict[str, str]], *, temperature: float
    ) -> str | MarkdownCallResult:
        ...


@dataclass(frozen=True)
class JudgeResult:
    task_id: str
    correct: bool
    rationale: str
    raw_response: str
    cached: bool = False
    cache_key: str = ""


class JudgeRunner:
    """Fixed, cacheable Judge exposed only through an offline evaluation method."""

    def __init__(
        self,
        model: JudgeMarkdownModel,
        cache_path: str | Path,
        *,
        usage_recorder: UsageRecorder | None = None,
        temperature: float = 0.1,
        max_parse_retries: int = 2,
        judge_id: str = "fixed-markdown-judge",
        model_id: str | None = None,
        usage_role: str = "judge",
        evidence_target: str | None = None,
    ):
        if not 0 <= max_parse_retries <= 2:
            raise ValueError("max_parse_retries must be between 0 and 2")
        self.model = model
        self.cache_path = Path(cache_path)
        self.usage_recorder = usage_recorder
        self.temperature = temperature
        self.max_parse_retries = max_parse_retries
        self.judge_id = judge_id
        self.model_id = model_id or judge_id
        self.usage_role = usage_role
        self.evidence_target = evidence_target

    @staticmethod
    def render_messages(
        question: str,
        reference_answer: str,
        predicted_answer: str,
        language: str = "zh-CN",
    ) -> list[dict[str, str]]:
        return [
            {
                "role": "system",
                "content": (
                    "你是离线 Judge。只评价已经完成的答案，不参与经验选择，"
                    "并严格使用要求的 Markdown 字段。"
                    if language == "zh-CN"
                    else "You are the offline Judge. Evaluate only completed answers, never participate in experience selection, and use the required Markdown fields."
                ),
            },
            {
                "role": "user",
                "content": JudgeRunner._render_prompt(
                    question, reference_answer, predicted_answer, language
                ),
            },
        ]

    @staticmethod
    def _render_prompt(
        question: str,
        reference_answer: str,
        predicted_answer: str,
        language: str = "zh-CN",
    ) -> str:
        if language == "en-US":
            return f"""# Offline answer evaluation

## Question

{question}

## Reference answer

{reference_answer}

## Answer to evaluate

{predicted_answer}

## Rule

Decide whether the answer correctly addresses the question. Wording and date formats may differ, but unsupported key facts are not allowed.

## Output format

Verdict: CORRECT or WRONG
Rationale: one short natural-language reason
"""
        if language != "zh-CN":
            raise ValueError("Judge language must be zh-CN or en-US")
        return f"""# 离线答案评价

## 问题

{question}

## 标准答案

{reference_answer}

## 待评价回答

{predicted_answer}

## 评价规则

判断待评价回答是否在语义上正确回答了问题。允许措辞和日期格式不同，但不得补充题目与标准答案均未支持的关键事实。

## 输出格式

判定：正确或错误
理由：一句简短的自然语言理由
"""

    @staticmethod
    def _parse(task_id: str, response: str) -> JudgeResult:
        fields: dict[str, str] = {}
        for name, value in _FIELD.findall(response):
            if name in fields and fields[name] != value.strip():
                raise ValueError(f"judge response contains conflicting {name} fields")
            fields[name] = value.strip()
        labels = {"正确": True, "错误": False, "CORRECT": True, "WRONG": False}
        label = fields.get("判定", fields.get("Verdict", ""))
        if label not in labels:
            raise ValueError("judge response is missing a valid 判定 field")
        rationale = fields.get("理由", fields.get("Rationale", ""))
        if not rationale:
            raise ValueError("judge response is missing the 理由 field")
        return JudgeResult(
            task_id=task_id,
            correct=labels[label],
            rationale=rationale,
            raw_response=response,
        )

    def _cache_key(self, judge_input: dict[str, str]) -> str:
        payload = {
            "judge_id": self.judge_id,
            "judge_model": self.model_id,
            "prompt_version": PROMPT_VERSION,
            "temperature": self.temperature,
            "question": judge_input["question"],
            "reference_answer": judge_input["reference_answer"],
            "predicted_answer": judge_input["predicted_answer"],
            "language": judge_input["language"],
        }
        canonical = json.dumps(
            payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _cached(self, cache_key: str) -> JudgeResult | None:
        if not self.cache_path.exists():
            return None
        for line in self.cache_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            if record["cache_key"] == cache_key:
                return JudgeResult(**record["result"])
        return None

    def _store(
        self, cache_key: str, judge_input: dict[str, str], result: JudgeResult
    ) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "cache_key": cache_key,
            "judge_id": self.judge_id,
            "prompt_version": PROMPT_VERSION,
            "input": judge_input,
            "result": asdict(result),
        }
        with self.cache_path.open("a", encoding="utf-8") as output:
            output.write(json.dumps(record, ensure_ascii=False) + "\n")

    def evaluate_offline(
        self,
        *,
        task_id: str,
        question: str,
        reference_answer: str,
        predicted_answer: str,
        language: str = "zh-CN",
    ) -> JudgeResult:
        """Evaluate a completed task; this API is not part of online selection."""

        judge_input = {
            "task_id": task_id,
            "question": question,
            "reference_answer": reference_answer,
            "predicted_answer": predicted_answer,
            "language": language,
        }
        cache_key = self._cache_key(judge_input)
        cached = self._cached(cache_key)
        if cached is not None:
            return replace(
                cached, task_id=task_id, cached=True, cache_key=cache_key
            )

        messages = self.render_messages(
            question, reference_answer, predicted_answer, language
        )
        request_count = 0
        token_observations: list[tuple[int | None, int | None]] = []
        cost_observations: list[float | None] = []
        started = perf_counter()
        result: JudgeResult | None = None
        try:
            for attempt in range(self.max_parse_retries + 1):
                request_count += 1
                response = self.model.chat_markdown(
                    messages, temperature=self.temperature
                )
                if isinstance(response, MarkdownCallResult):
                    content = response.content
                    request_count += response.retries
                    token_observations.append(
                        (response.prompt_tokens, response.completion_tokens)
                    )
                    cost_observations.append(response.cost_cny)
                else:
                    content = response
                    provider_usage = None
                    consume_usage = getattr(
                        self.model, "consume_markdown_usage", None
                    )
                    if callable(consume_usage):
                        provider_usage = consume_usage()
                    provider_usage = provider_usage or {}
                    request_count += int(provider_usage.get("retries", 0))
                    token_observations.append(
                        (
                            provider_usage.get("prompt_tokens"),
                            provider_usage.get("completion_tokens"),
                        )
                    )
                    cost_observations.append(provider_usage.get("cost_cny"))
                try:
                    result = self._parse(task_id, content)
                    break
                except ValueError:
                    if attempt == self.max_parse_retries:
                        raise
                    messages = [
                        *messages,
                        {"role": "assistant", "content": content},
                        {
                            "role": "user",
                            "content": (
                                "上一次回复无法解析。请仅按以下 Markdown 字段重答：\n\n"
                                "判定：正确或错误\n理由：一句简短理由"
                                if language == "zh-CN"
                                else "The previous response could not be parsed. Reply only with:\n\nVerdict: CORRECT or WRONG\nRationale: one short reason"
                            ),
                        },
                    ]
        finally:
            if self.usage_recorder is not None and request_count:
                prompt_values = [value[0] for value in token_observations]
                completion_values = [value[1] for value in token_observations]
                self.usage_recorder.record(
                    UsageRecord(
                        task_id=task_id,
                        role=self.usage_role,
                        request_count=request_count,
                        prompt_tokens=(
                            None
                            if not prompt_values
                            or any(value is None for value in prompt_values)
                            else sum(
                                value for value in prompt_values if value is not None
                            )
                        ),
                        completion_tokens=(
                            None
                            if not completion_values
                            or any(value is None for value in completion_values)
                            else sum(
                                value
                                for value in completion_values
                                if value is not None
                            )
                        ),
                        retries=request_count - 1,
                        latency_seconds=perf_counter() - started,
                        evidence_target=self.evidence_target,
                        cost_cny=(
                            None
                            if not cost_observations
                            or any(value is None for value in cost_observations)
                            else sum(
                                value
                                for value in cost_observations
                                if value is not None
                            )
                        ),
                    )
                )

        assert result is not None
        result = replace(result, cache_key=cache_key)
        self._store(cache_key, judge_input, result)
        return result
