from experience_control.core.models import MemoryBundle


def render_memory_card(bundle: MemoryBundle) -> str:
    source = "、".join(bundle.source_turn_ids) or "未知"
    evidence = "\n".join(f"> {text}" for text in bundle.source_texts) or "> 无"
    usage = "\n".join(f"- {note}" for note in bundle.usage_notes) or "暂无。"
    timestamp = bundle.timestamp or "未知"
    return f"""## 候选记忆 {bundle.memory_id}

时间：{timestamp}  
来源：原始 turn {source}

事件摘要：
{bundle.summary}

原始依据：
{evidence}

历史使用说明：
{usage}
"""
