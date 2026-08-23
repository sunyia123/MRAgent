from experience_control.selection.set_parser import (
    parse_relation_blind_scores,
    parse_set_selection,
    parse_set_verification,
)


def parse_selection_zh(markdown: str, **kwargs):
    return parse_set_selection(markdown, locale="zh-CN", **kwargs)


def parse_verification_zh(markdown: str, **kwargs):
    return parse_set_verification(markdown, locale="zh-CN", **kwargs)


def parse_relation_blind_zh(markdown: str, **kwargs):
    return parse_relation_blind_scores(markdown, locale="zh-CN", **kwargs)


__all__ = [
    "parse_relation_blind_zh",
    "parse_selection_zh",
    "parse_verification_zh",
]
