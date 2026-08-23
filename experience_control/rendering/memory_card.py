from experience_control.core.models import MemoryBundle


def render_memory_card(bundle: MemoryBundle) -> str:
    source = "、".join(bundle.source_turn_ids) or "未知"
    evidence = "\n".join(f"> {text}" for text in bundle.source_texts) or "> 无"
    usage = "\n".join(f"- {note}" for note in bundle.usage_notes) or "暂无。"
    relations = "\n".join(
        f"- {relation.relation_type} → {relation.target_memory_id}"
        + (f"：{relation.note}" if relation.note else "")
        for relation in bundle.relations
    )
    relation_section = (
        f"\n\n历史经验关系：\n{relations}" if relations else ""
    )
    timestamp = bundle.timestamp or "未知"
    return f"""## 候选记忆 {bundle.memory_id}

时间：{timestamp}  
来源：原始 turn {source}

事件摘要：
{bundle.summary}

原始依据：
{evidence}

历史使用说明：
{usage}{relation_section}
"""
