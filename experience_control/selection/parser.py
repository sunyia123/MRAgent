from __future__ import annotations

import re
from collections.abc import Collection

from experience_control.selection.common import (
    MarkdownParseError,
    PairDecision,
    SelectionDecision,
)


_FIELD_NAMES = (
    "处理",
    "替换目标",
    "是否继续检查候选",
    "理由",
    "补全的信息",
    "补全或修正的信息",
    "仍缺信息",
    "联合经验",
    "解决的信息",
)
_FIELD = re.compile(
    rf"^(?:#{{1,6}}\s*)?({'|'.join(_FIELD_NAMES)})\s*[：:]\s*(.*)$"
)


def _fields(markdown: str) -> dict[str, str]:
    if re.search(r"^(?:#{1,6}\s*)?答案\s*[：:]", markdown, re.MULTILINE):
        raise MarkdownParseError("Selector 不得输出答案字段")
    fields: dict[str, list[str]] = {}
    current: str | None = None
    for line in markdown.splitlines():
        if line.strip().startswith("```"):
            continue
        match = _FIELD.match(line.strip())
        if match:
            current = match.group(1)
            fields[current] = [match.group(2).strip()]
        elif current is not None and line.strip():
            fields[current].append(line.strip())
    return {name: "\n".join(parts).strip() for name, parts in fields.items()}


def _required(fields: dict[str, str], name: str) -> str:
    value = fields.get(name, "").strip()
    if not value:
        raise MarkdownParseError(f"缺少字段：{name}")
    return value


def _continuation(value: str) -> bool:
    normalized = value.strip().rstrip("。")
    if normalized == "是":
        return True
    if normalized == "否":
        return False
    raise MarkdownParseError("是否继续检查候选只能填写“是”或“否”")


def parse_selection_decision(
    markdown: str,
    *,
    candidate_id: str,
    allow_replace: bool,
    current_memory_ids: Collection[str] = (),
) -> SelectionDecision:
    fields = _fields(markdown)
    action = _required(fields, "处理")
    allowed = {"纳入", "待组合", "排除"}
    if allow_replace:
        allowed.add("替换")
    if action not in allowed:
        raise MarkdownParseError(f"处理动作必须属于：{'、'.join(sorted(allowed))}")

    target = fields.get("替换目标", "").strip() or None
    if action == "替换":
        if target is None:
            raise MarkdownParseError("替换动作必须填写替换目标")
        if target not in current_memory_ids:
            raise MarkdownParseError("替换目标不在当前已选经验集")
        if target == candidate_id:
            raise MarkdownParseError("候选不能替换自身")
    elif target is not None and target != "无":
        raise MarkdownParseError("非替换动作不得填写替换目标")
    else:
        target = None

    return SelectionDecision(
        candidate_id=candidate_id,
        action=action,  # type: ignore[arg-type]
        continue_checking=_continuation(_required(fields, "是否继续检查候选")),
        reason=_required(fields, "理由"),
        information_gain=(
            fields.get("补全或修正的信息")
            or fields.get("补全的信息")
            or "无"
        ).strip(),
        missing_information=(fields.get("仍缺信息") or "无").strip(),
        replacement_target_id=target,
        raw_markdown=markdown,
        raw_attempts=(markdown,),
    )


def parse_pair_decision(
    markdown: str, *, candidate_ids: tuple[str, str]
) -> PairDecision:
    fields = _fields(markdown)
    action = _required(fields, "处理")
    if action not in {"联合纳入", "排除"}:
        raise MarkdownParseError("Pair 处理动作只能是“联合纳入”或“排除”")

    raw_ids = fields.get("联合经验", "").strip()
    selected_ids = tuple(
        value for value in re.split(r"[,，、\s]+", raw_ids) if value and value != "无"
    )
    if action == "联合纳入" and set(selected_ids) != set(candidate_ids):
        raise MarkdownParseError("联合纳入必须准确填写当前候选对的两个经验 ID")
    if action == "排除" and selected_ids:
        raise MarkdownParseError("排除动作的联合经验必须填写“无”")

    return PairDecision(
        candidate_ids=candidate_ids,
        include_together=action == "联合纳入",
        continue_checking=_continuation(_required(fields, "是否继续检查候选")),
        reason=_required(fields, "理由"),
        resolved_information=(fields.get("解决的信息") or "无").strip(),
        missing_information=(fields.get("仍缺信息") or "无").strip(),
        raw_markdown=markdown,
        raw_attempts=(markdown,),
    )
