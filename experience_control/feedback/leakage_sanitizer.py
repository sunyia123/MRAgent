from __future__ import annotations

import re
from collections.abc import Iterable


def _normalize(text: str) -> str:
    return re.sub(r"\s+", "", text).casefold()


class LeakageSanitizer:
    """Reject sidecar text that reproduces a full question or reference answer."""

    def validate(self, values: Iterable[str], *, forbidden_texts: Iterable[str]) -> None:
        normalized_values = tuple(_normalize(value) for value in values if value)
        for forbidden in forbidden_texts:
            needle = _normalize(forbidden)
            if not needle:
                continue
            if any(needle in value for value in normalized_values):
                raise ValueError("sidecar update contains forbidden task or answer text")
