from experience_control.core.models import TaskBrief


def _render_items(items: tuple[str, ...], empty_text: str) -> str:
    if not items:
        return empty_text
    return "\n".join(f"- {item}" for item in items)


def render_task_brief(task: TaskBrief) -> str:
    anchor = task.temporal_anchor or "未提供"
    return f"""# 当前任务

{task.objective}

# 已经确认

{_render_items(task.known_information, "目前还没有确认信息。")}

# 仍需查清

{_render_items(task.unresolved_requirements, "无。")}

# 需要排除

{_render_items(task.exclusions, "无。")}

# 时间锚点

{anchor}
"""
