from collections.abc import Sequence

from experience_control.core.models import MemoryBundle, TaskBrief
from experience_control.rendering.memory_card import render_memory_card


def render_reader_prompt(task: TaskBrief, bundles: Sequence[MemoryBundle]) -> str:
    cards = "\n\n".join(render_memory_card(bundle) for bundle in bundles)
    if not cards:
        cards = "未选择任何历史记忆。"
    return f"""# 问题

{task.raw_question}

# 可使用的历史记忆

{cards}

# 输出格式

答案：直接回答问题
使用的记忆：用逗号分隔记忆 ID；未使用则写“无”
依据：简要说明答案如何由所列记忆支持
"""
