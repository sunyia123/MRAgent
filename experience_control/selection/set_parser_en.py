from experience_control.selection.set_parser import (
    parse_relation_blind_scores,
    parse_set_selection,
    parse_set_verification,
)


def parse_selection_en(markdown: str, **kwargs):
    return parse_set_selection(markdown, locale="en-US", **kwargs)


def parse_verification_en(markdown: str, **kwargs):
    return parse_set_verification(markdown, locale="en-US", **kwargs)


def parse_relation_blind_en(markdown: str, **kwargs):
    return parse_relation_blind_scores(markdown, locale="en-US", **kwargs)


__all__ = [
    "parse_relation_blind_en",
    "parse_selection_en",
    "parse_verification_en",
]
