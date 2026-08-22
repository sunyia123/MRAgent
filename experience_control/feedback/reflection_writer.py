from __future__ import annotations

import re
from dataclasses import dataclass

from experience_control.core.models import MemoryBundle, MemoryRelation, TaskBrief
from experience_control.feedback.contribution_reviewer import ContributionItem
from experience_control.rendering.memory_card import render_memory_card
from experience_control.rendering.task_brief import render_task_brief


_RELATION_TYPES = {"combine_with", "prefer_over", "avoid_for"}


@dataclass(frozen=True)
class ReflectionUpdate:
    memory_id: str
    usage_note: str
    priority_delta: int
    relations: tuple[MemoryRelation, ...]
    raw_response: str


def parse_reflection_update(response: str, memory_id: str) -> ReflectionUpdate:
    note_match = re.search(r"^使用说明\s*[：:]\s*(.+)$", response, re.MULTILINE)
    priority_match = re.search(r"^优先级变化\s*[：:]\s*([+-]?\d+)$", response, re.MULTILINE)
    if not note_match or not priority_match:
        raise ValueError("reflection response is missing usage note or priority delta")
    priority_delta = int(priority_match.group(1))
    if priority_delta not in {-1, 0, 1}:
        raise ValueError("priority delta must be -1, 0, or +1")

    relations = []
    for relation_type, target, note in re.findall(
        r"^-\s*(combine_with|prefer_over|avoid_for)\s*[：:]\s*(\S+)"
        r"(?:\s*[—-]\s*(.+))?$",
        response,
        re.MULTILINE,
    ):
        if relation_type not in _RELATION_TYPES:
            raise ValueError(f"unsupported relation type: {relation_type}")
        relations.append(MemoryRelation(relation_type, target, note.strip()))
    return ReflectionUpdate(
        memory_id=memory_id,
        usage_note=note_match.group(1).strip(),
        priority_delta=priority_delta,
        relations=tuple(relations),
        raw_response=response,
    )


class ReflectionWriter:
    def __init__(
        self, model, *, temperature: float = 0.1, max_retries: int = 2
    ):
        if not 0 <= max_retries <= 2:
            raise ValueError("max_retries must be between 0 and 2")
        self.model = model
        self.temperature = temperature
        self.max_retries = max_retries

    def write(
        self,
        task: TaskBrief,
        bundle: MemoryBundle,
        review: ContributionItem,
        *,
        result_correct: bool,
    ) -> ReflectionUpdate:
        prompt = f"""{render_task_brief(task)}

# 原始经验

{render_memory_card(bundle)}

# 贡献复盘

判断：{review.label}
依据：{review.evidence}
以后如何使用：{review.usage_guidance}
任务结果：{'正确' if result_correct else '错误'}

# 写回要求

只生成适用范围、排除条件和经验关系。不得复述完整问题或答案。
关系只能是 combine_with、prefer_over、avoid_for；没有关系则写“关系：无”。

# 输出格式

使用说明：一句自然语言说明
优先级变化：0
关系：
- combine_with：M-OTHER — 关系说明
"""
        messages = [
            {
                "role": "system",
                "content": "你将贡献复盘转化为版本化旁路使用规则，不修改原始事实。",
            },
            {"role": "user", "content": prompt},
        ]
        last_error = ""
        for _ in range(self.max_retries + 1):
            response = self.model.chat_markdown(
                messages,
                temperature=self.temperature,
            )
            try:
                return parse_reflection_update(response, bundle.memory_id)
            except ValueError as error:
                last_error = str(error)
                messages.extend(
                    [
                        {"role": "assistant", "content": response},
                        {
                            "role": "user",
                            "content": (
                                f"上次输出无法解析：{last_error}\n"
                                "请只按原 Markdown 字段格式修正。"
                            ),
                        },
                    ]
                )
        raise ValueError(
            f"reflection response failed after {self.max_retries + 1} attempts: "
            f"{last_error}"
        )
