from __future__ import annotations

import os
import re
import hashlib
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

import requests


DEFAULT_BASE_URL = "https://api.siliconflow.cn/v1"
DEFAULT_POOL_ENV = "SILICONFLOW_API_KEY_POOL"
DEFAULT_POOL_FILE = (
    Path(__file__).resolve().parents[1]
    / ".local"
    / "siliconflow_api_keys.txt"
)


class NoAvailableSiliconFlowKey(RuntimeError):
    pass


class SiliconFlowKeyProbeError(RuntimeError):
    pass


class SiliconFlowKeyPoolFileError(RuntimeError):
    pass


@dataclass(frozen=True)
class SiliconFlowKeyLease:
    index: int
    api_key: str
    fingerprint: str


def check_siliconflow_key(
    api_key: str,
    *,
    base_url: str = DEFAULT_BASE_URL,
    timeout: float = 10.0,
) -> bool:
    """Return whether a key is accepted by SiliconFlow's model-list endpoint."""
    try:
        response = requests.get(
            f"{base_url.rstrip('/')}/models",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout,
        )
    except requests.RequestException as error:
        raise SiliconFlowKeyProbeError(
            "SiliconFlow key probe could not reach the provider"
        ) from error

    if response.status_code in (401, 403):
        return False
    if response.status_code == 429 or response.status_code >= 500:
        raise SiliconFlowKeyProbeError(
            f"SiliconFlow key probe failed with HTTP {response.status_code}"
        )
    if response.status_code != 200:
        raise SiliconFlowKeyProbeError(
            f"SiliconFlow key probe returned unexpected HTTP {response.status_code}"
        )

    return True


def is_balance_exhaustion_error(error: BaseException) -> bool:
    """Recognize SiliconFlow's explicit account-balance exhaustion response."""
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if getattr(current, "status_code", None) == 402:
            return True
        response = getattr(current, "response", None)
        if getattr(response, "status_code", None) == 402:
            return True
        payload: Any = None
        if response is not None:
            try:
                payload = response.json()
            except (TypeError, ValueError, AttributeError):
                payload = None
        if isinstance(payload, dict) and payload.get("code") == 30001:
            return True
        current = current.__cause__ or current.__context__
    return False


def _keys_from_env(variable: str) -> tuple[str, ...]:
    raw_pool = os.getenv(variable, "")
    return tuple(
        part.strip()
        for part in re.split(r"[,;\r\n]+", raw_pool)
        if part.strip()
    )


def load_siliconflow_keys(path: str | Path = DEFAULT_POOL_FILE) -> tuple[str, ...]:
    pool_path = Path(path)
    try:
        lines = pool_path.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise SiliconFlowKeyPoolFileError(
            f"Could not read SiliconFlow API key pool file: {pool_path}"
        ) from error
    return tuple(
        line.strip()
        for line in lines
        if line.strip() and not line.lstrip().startswith("#")
    )


class SiliconFlowKeyRouter:
    def __init__(
        self,
        api_keys: Iterable[str],
        *,
        probe: Callable[[str], bool] = check_siliconflow_key,
    ) -> None:
        self._api_keys = tuple(
            dict.fromkeys(key.strip() for key in api_keys if key.strip())
        )
        if not self._api_keys:
            raise ValueError("SiliconFlow API key pool is empty")
        self._probe = probe
        self._current_index = 0
        self._depleted_indexes: set[int] = set()

    @classmethod
    def from_env(
        cls,
        variable: str = DEFAULT_POOL_ENV,
        *,
        probe: Callable[[str], bool] = check_siliconflow_key,
    ) -> "SiliconFlowKeyRouter":
        return cls(_keys_from_env(variable), probe=probe)

    @classmethod
    def from_file(
        cls,
        path: str | Path = DEFAULT_POOL_FILE,
        *,
        probe: Callable[[str], bool] = check_siliconflow_key,
    ) -> "SiliconFlowKeyRouter":
        return cls(load_siliconflow_keys(path), probe=probe)

    @property
    def current_index(self) -> int:
        return self._current_index

    @property
    def current_key(self) -> str:
        return self._api_keys[self._current_index]

    def select_key(self) -> str:
        """Return the first usable key, starting from the current pool position."""
        indexes = [
            (self._current_index + offset) % len(self._api_keys)
            for offset in range(len(self._api_keys))
            if (self._current_index + offset) % len(self._api_keys)
            not in self._depleted_indexes
        ]
        return self._select_from(indexes, checked_count=len(indexes))

    def _select_from(self, indexes: Iterable[int], *, checked_count: int) -> str:
        for index in indexes:
            if self._probe(self._api_keys[index]):
                self._current_index = index
                return self._api_keys[index]
        raise NoAvailableSiliconFlowKey(
            f"No usable SiliconFlow API key in pool ({checked_count} checked)"
        )

    def rotate_key(self) -> str:
        """Mark the current key depleted and select the next authenticated key."""
        self._depleted_indexes.add(self._current_index)
        indexes = [
            (self._current_index + offset) % len(self._api_keys)
            for offset in range(1, len(self._api_keys))
            if (self._current_index + offset) % len(self._api_keys)
            not in self._depleted_indexes
        ]
        return self._select_from(indexes, checked_count=len(indexes))


class ConcurrentSiliconFlowKeyRouter:
    """Lease at most one in-flight request per usable SiliconFlow key."""

    def __init__(
        self,
        api_keys: Iterable[str],
        *,
        probe: Callable[[str], bool] = check_siliconflow_key,
        max_concurrency: int = 4,
    ) -> None:
        keys = tuple(dict.fromkeys(key.strip() for key in api_keys if key.strip()))
        if not keys:
            raise ValueError("SiliconFlow API key pool is empty")
        usable = tuple(key for key in keys if probe(key))
        if not usable:
            raise NoAvailableSiliconFlowKey(
                f"No usable SiliconFlow API key in pool ({len(keys)} checked)"
            )
        self._api_keys = usable
        self._limit = min(len(usable), max(1, int(max_concurrency)))
        self._in_flight: set[int] = set()
        self._depleted: set[int] = set()
        self._cooldown_until: dict[int, float] = {}
        self._next_index = 0
        self._condition = threading.Condition()

    @classmethod
    def from_file(
        cls,
        path: str | Path = DEFAULT_POOL_FILE,
        *,
        probe: Callable[[str], bool] = check_siliconflow_key,
        max_concurrency: int = 4,
    ) -> "ConcurrentSiliconFlowKeyRouter":
        return cls(
            load_siliconflow_keys(path),
            probe=probe,
            max_concurrency=max_concurrency,
        )

    @property
    def usable_key_count(self) -> int:
        return len(self._api_keys) - len(self._depleted)

    @property
    def max_concurrency(self) -> int:
        return self._limit

    @staticmethod
    def fingerprint(api_key: str) -> str:
        return hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:12]

    def _available_index(self, now: float) -> int | None:
        if len(self._in_flight) >= self._limit:
            return None
        for offset in range(len(self._api_keys)):
            index = (self._next_index + offset) % len(self._api_keys)
            if index in self._depleted or index in self._in_flight:
                continue
            if self._cooldown_until.get(index, 0.0) > now:
                continue
            return index
        return None

    def acquire(self, *, timeout: float = 180.0) -> SiliconFlowKeyLease:
        deadline = time.monotonic() + timeout
        with self._condition:
            while True:
                if self.usable_key_count <= 0:
                    raise NoAvailableSiliconFlowKey(
                        "No usable SiliconFlow API key remains"
                    )
                now = time.monotonic()
                index = self._available_index(now)
                if index is not None:
                    self._in_flight.add(index)
                    self._next_index = (index + 1) % len(self._api_keys)
                    key = self._api_keys[index]
                    return SiliconFlowKeyLease(
                        index=index,
                        api_key=key,
                        fingerprint=self.fingerprint(key),
                    )
                remaining = deadline - now
                if remaining <= 0:
                    raise NoAvailableSiliconFlowKey(
                        "Timed out waiting for a SiliconFlow API key lease"
                    )
                cooldowns = [
                    value - now
                    for index, value in self._cooldown_until.items()
                    if index not in self._depleted and value > now
                ]
                self._condition.wait(
                    timeout=min(remaining, min(cooldowns) if cooldowns else 1.0)
                )

    def release(self, lease: SiliconFlowKeyLease) -> None:
        with self._condition:
            self._in_flight.discard(lease.index)
            self._condition.notify_all()

    @contextmanager
    def lease(self, *, timeout: float = 180.0):
        value = self.acquire(timeout=timeout)
        try:
            yield value
        finally:
            self.release(value)

    def mark_balance_exhausted(self, lease: SiliconFlowKeyLease) -> None:
        with self._condition:
            self._depleted.add(lease.index)
            self._condition.notify_all()

    def mark_rate_limited(
        self, lease: SiliconFlowKeyLease, *, cooldown_seconds: float = 30.0
    ) -> None:
        with self._condition:
            self._cooldown_until[lease.index] = max(
                self._cooldown_until.get(lease.index, 0.0),
                time.monotonic() + max(1.0, cooldown_seconds),
            )
            self._condition.notify_all()
