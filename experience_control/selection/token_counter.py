from __future__ import annotations

import math
import re


TOKEN_COUNTER_VERSION = "fixed-token-budget-v1"
_PIECE = re.compile(
    r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]"
    r"|[A-Za-z0-9_]+"
    r"|[^\s]"
)


def fixed_token_count(text: str) -> int:
    """Deterministic local budget units: CJK/punctuation=1, Latin bytes/4."""
    total = 0
    for piece in _PIECE.findall(text):
        if piece.isascii() and (piece.isalnum() or "_" in piece):
            total += max(1, math.ceil(len(piece.encode("utf-8")) / 4))
        else:
            total += 1
    return total
