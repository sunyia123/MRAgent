from __future__ import annotations

from typing import Literal, cast


Locale = Literal["zh-CN", "en-US"]

RELATION_LABELS = {
    "zh-CN": {
        "互补": "complementary",
        "冗余": "redundant",
        "替代": "replacement",
        "冲突": "conflicting",
        "独立": "independent",
    },
    "en-US": {
        "complementary": "complementary",
        "redundant": "redundant",
        "replacement": "replacement",
        "conflict": "conflicting",
        "conflicting": "conflicting",
        "independent": "independent",
    },
}

MEMBER_LABELS = {
    "zh-CN": {
        "有帮助": "helpful",
        "无明显作用": "no_clear_effect",
        "造成误导": "misleading",
    },
    "en-US": {
        "helpful": "helpful",
        "no clear effect": "no_clear_effect",
        "misleading": "misleading",
    },
}


def normalize_locale(value: str) -> Locale:
    if value not in {"zh-CN", "en-US"}:
        raise ValueError("locale must be zh-CN or en-US")
    return cast(Locale, value)


def markdown_repair_instruction(locale: str, error: Exception) -> str:
    if normalize_locale(locale) == "zh-CN":
        return f"上一条输出无法按约定读取：{error}\n请修正格式，只重新输出要求的中文 Markdown 字段。"
    return (
        f"The previous output could not be parsed: {error}\n"
        "Correct the format and output only the required English Markdown fields."
    )


__all__ = [
    "Locale",
    "MEMBER_LABELS",
    "RELATION_LABELS",
    "markdown_repair_instruction",
    "normalize_locale",
]
