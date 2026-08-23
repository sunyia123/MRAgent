from experience_control.core.models import MemoryBundle


def render_memory_card(
    bundle: MemoryBundle,
    *,
    locale: str = "zh-CN",
    include_usage_metadata: bool = True,
) -> str:
    session_ids = ", ".join(bundle.source_session_ids) or "unknown"
    source = "、".join(bundle.source_turn_ids) or "未知"
    evidence = "\n".join(f"> {text}" for text in bundle.source_texts) or "> 无"
    relations = "\n".join(
        f"- {relation.relation_type} → {relation.target_memory_id}"
        + (f"：{relation.note}" if relation.note else "")
        for relation in bundle.relations
    )
    timestamp = bundle.timestamp or "未知"
    if locale == "en-US":
        usage = "\n".join(f"- {note}" for note in bundle.usage_notes) or "None."
        relation_section = (
            f"\n\nHistorical experience relations:\n{relations}"
            if relations and include_usage_metadata
            else ""
        )
        usage_section = (
            f"\n\nHistorical usage guidance:\n{usage}{relation_section}"
            if include_usage_metadata
            else ""
        )
        return f"""## Candidate experience {bundle.memory_id}

Title: {bundle.title}
Time: {timestamp}
Source sessions: {session_ids}
Source turns: {source}

Original source text:
{evidence}{usage_section}
"""
    if locale != "zh-CN":
        raise ValueError("memory-card locale must be zh-CN or en-US")
    usage = "\n".join(f"- {note}" for note in bundle.usage_notes) or "暂无。"
    relation_section = (
        f"\n\n历史经验关系：\n{relations}" if relations else ""
    )
    usage_section = (
        f"\n\n历史使用说明：\n{usage}{relation_section}"
        if include_usage_metadata
        else ""
    )
    return f"""## 候选记忆 {bundle.memory_id}

时间：{timestamp}  
来源：原始 turn {source}

事件摘要：
{bundle.summary}

原始依据：
{evidence}{usage_section}
"""
