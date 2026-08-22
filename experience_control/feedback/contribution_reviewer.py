from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Sequence

from experience_control.core.models import MemoryBundle, ReaderResult, TaskBrief
from experience_control.rendering.memory_card import render_memory_card


REVIEW_LABELS = {"有帮助", "无明显作用", "造成误导"}
_HEADER = re.compile(r"^##\s*记忆\s+(\S+)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class ContributionItem:
    memory_id: str
    label: str
    evidence: str
    usage_guidance: str


@dataclass(frozen=True)
class ContributionReview:
    items: tuple[ContributionItem, ...]
    raw_response: str
    attempts: int


def _field(block: str, name: str, next_name: str | None = None) -> str:
    end = rf"(?=^\s*{re.escape(next_name)}\s*[：:]|\Z)" if next_name else r"\Z"
    match = re.search(
        rf"^\s*{re.escape(name)}\s*[：:]\s*(.*?)\s*{end}",
        block,
        re.MULTILINE | re.DOTALL,
    )
    return match.group(1).strip() if match else ""


def parse_contribution_review(
    response: str, expected_memory_ids: Sequence[str]
) -> tuple[ContributionItem, ...]:
    headers = list(_HEADER.finditer(response))
    items = []
    for index, header in enumerate(headers):
        memory_id = header.group(1)
        block_end = headers[index + 1].start() if index + 1 < len(headers) else len(response)
        block = response[header.end() : block_end]
        label = _field(block, "判断", "依据")
        evidence = _field(block, "依据", "以后如何使用")
        guidance = _field(block, "以后如何使用")
        if label not in REVIEW_LABELS or not evidence or not guidance:
            raise ValueError(f"invalid contribution review for {memory_id}")
        items.append(ContributionItem(memory_id, label, evidence, guidance))

    expected = tuple(expected_memory_ids)
    actual = tuple(item.memory_id for item in items)
    if len(set(actual)) != len(actual) or set(actual) != set(expected):
        raise ValueError(
            f"reviewed memory IDs must match selected memories exactly: {actual} != {expected}"
        )
    return tuple(items)


class ContributionReviewer:
    def __init__(self, model, *, temperature: float = 0.1, max_retries: int = 2):
        self.model = model
        self.temperature = temperature
        self.max_retries = max_retries

    def review(
        self,
        task: TaskBrief,
        bundles: Sequence[MemoryBundle],
        reader_result: ReaderResult,
        *,
        result_correct: bool,
    ) -> ContributionReview:
        cards = "\n\n".join(render_memory_card(bundle) for bundle in bundles)
        prompt = f"""# 当前问题

{task.raw_question}

# 最终使用的经验

{cards}

# Reader 结果

答案：{reader_result.answer}
引用经验：{', '.join(reader_result.cited_memory_ids) or '无'}
依据：{reader_result.rationale}
任务结果：{'正确' if result_correct else '错误'}

# 复盘要求

对每条经验恰好判断一次，只能使用“有帮助”“无明显作用”“造成误导”。
不要提出新答案，不要参与候选选择。

# 输出格式

## 记忆 M-ID
判断：有帮助
依据：说明该经验在已发生的 Reader 轨迹中起到的作用
以后如何使用：只写适用或排除条件，不复述完整问题与答案
"""
        messages = [
            {
                "role": "system",
                "content": "你是任务完成后的逐经验贡献复盘器，不参与在线选择。",
            },
            {"role": "user", "content": prompt},
        ]
        expected = tuple(bundle.memory_id for bundle in bundles)
        last_error = ""
        for attempt in range(1, self.max_retries + 2):
            response = self.model.chat_markdown(
                messages, temperature=self.temperature
            )
            try:
                items = parse_contribution_review(response, expected)
                return ContributionReview(items, response, attempt)
            except ValueError as error:
                last_error = str(error)
                messages.extend(
                    [
                        {"role": "assistant", "content": response},
                        {
                            "role": "user",
                            "content": (
                                "上次输出无法解析："
                                f"{last_error}\n请按原格式修正，并覆盖每个经验 ID 恰好一次。"
                            ),
                        },
                    ]
                )
        raise ValueError(
            f"contribution review failed after {self.max_retries + 1} attempts: {last_error}"
        )
