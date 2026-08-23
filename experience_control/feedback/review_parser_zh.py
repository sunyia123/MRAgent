from experience_control.feedback.review_parser import parse_contextual_set_review


def parse_review_zh(markdown: str, **kwargs):
    return parse_contextual_set_review(markdown, locale="zh-CN", **kwargs)


__all__ = ["parse_review_zh"]
