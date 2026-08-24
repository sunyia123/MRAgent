from __future__ import annotations

import re
from collections.abc import Iterable


def _normalize(text: str) -> str:
    return re.sub(r"\s+", "", text).casefold()


def _contains_forbidden(value: str, forbidden: str) -> bool:
    stripped = forbidden.strip()
    if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", stripped):
        return re.search(
            rf"(?<![\w])(?<!\d\.){re.escape(stripped)}(?![\w])(?!\.\d)",
            value.casefold(),
        ) is not None
    return _normalize(forbidden) in _normalize(value)


class LeakageSanitizer:
    """Reject sidecar text that reproduces a full question or reference answer."""

    def validate(self, values: Iterable[str], *, forbidden_texts: Iterable[str]) -> None:
        text_values = tuple(value for value in values if value)
        for forbidden in forbidden_texts:
            if not _normalize(forbidden):
                continue
            if any(_contains_forbidden(value, forbidden) for value in text_values):
                raise ValueError("sidecar update contains forbidden task or answer text")
