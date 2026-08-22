from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar


T = TypeVar("T")


def repeat_call(call: Callable[[int], T], repeats: int) -> tuple[T, ...]:
    if repeats < 1:
        raise ValueError("repeats must be positive")
    return tuple(call(index) for index in range(repeats))
