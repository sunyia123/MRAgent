from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

import pandas as pd
import httpx
import requests
from jsonschema import Draft202012Validator
from openai import APIConnectionError, APIStatusError, OpenAI


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from llm.siliconflow_key_router import (  # noqa: E402
    DEFAULT_BASE_URL,
    ConcurrentSiliconFlowKeyRouter,
    load_siliconflow_keys,
)


PROTOCOL_VERSION = "finance-event-chain-full-v1"
MODEL_ID = "deepseek-ai/DeepSeek-V4-Flash"
TEMPERATURE = 0.1
SEED = 71
MAX_CONCURRENCY = 4
MAX_PARSE_RETRIES = 2
MAX_EVENTS_PER_DAY = 8
MAX_NEWS_PER_DAY = 200
MAX_NEWS_CHARS = 52_000
MAX_LINK_CANDIDATES = 60
MAX_CHAIN_HISTORY_EVENTS = 16
MAX_EVENT_CONTEXT_CHARS = 18_000
INPUT_CNY_PER_MILLION = 0.50
OUTPUT_CNY_PER_MILLION = 1.00
TZ8 = timezone(timedelta(hours=8))

SOURCE_ROOT = Path(r"D:\Desktop\Study\0-Project\xiaoximian\archive\research_data")
NEWS_ROOT = SOURCE_ROOT / "05_by_stock"
PRICE_ROOT = SOURCE_ROOT / "02_raw_price"
SCHEMA_ROOT = ROOT / "schemas" / "finance_event_chain"
PROMPT_ROOT = ROOT / "prompts" / "finance_event_chain"
MANIFEST_PATH = ROOT / "manifests" / "finance_event_chain_full_2024.json"
REPORT_PATH = ROOT / "reports" / "Finance_金融事件链时序对照_全量先导实验.md"

STOCKS = {
    "600519": {"name": "贵州茅台", "news": "贵州茅台_news_with_events.csv"},
    "601600": {"name": "中国铝业", "news": "中国铝业_news_with_events.csv"},
}
METHODS = (
    "market_only",
    "isolated_current_event",
    "unrelated_history_control",
    "related_event_chain",
)


class ExperimentProtocolError(RuntimeError):
    pass


class ChatLimitReached(RuntimeError):
    pass


@dataclass(frozen=True)
class ExperimentConfig:
    protocol_version: str
    model_id: str
    temperature: float
    seed: int
    max_concurrency: int
    max_parse_retries: int
    max_events_per_day: int
    max_news_per_day: int
    max_news_chars: int
    max_link_candidates: int
    max_chain_history_events: int
    max_event_context_chars: int
    normal_chat_calls: int
    hard_chat_limit: int
    benchmark_definition: str
    prediction_horizon: str
    prompt_versions: Mapping[str, str]
    source_root: str
    source_hashes: Mapping[str, str]


@dataclass(frozen=True)
class CallResult:
    parsed: Mapping[str, Any]
    raw_response: str
    input_hash: str
    output_hash: str
    cached: bool
    request_count: int
    prompt_tokens: int | None
    completion_tokens: int | None
    latency_seconds: float
    cost_cny: float | None


_FILE_LOCK = threading.Lock()
_TOKEN_PIECE = re.compile(
    r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]|[A-Za-z0-9_]+|[^\s]"
)


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def fixed_token_count(text: str) -> int:
    total = 0
    for piece in _TOKEN_PIECE.findall(text):
        if piece.isascii() and (piece.isalnum() or "_" in piece):
            total += max(1, math.ceil(len(piece.encode("utf-8")) / 4))
        else:
            total += 1
    return total


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(value, encoding="utf-8")
    os.replace(temporary, path)


def atomic_json(path: Path, value: Any) -> None:
    atomic_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def append_jsonl(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with _FILE_LOCK:
        with path.open("a", encoding="utf-8", newline="\n") as output:
            output.write(json.dumps(value, ensure_ascii=False) + "\n")
            output.flush()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def git_value(*args: str) -> str:
    return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True).strip()


def current_commit() -> str:
    return git_value("rev-parse", "HEAD")


def ensure_clean_worktree() -> None:
    status = git_value("status", "--porcelain")
    if status:
        raise ExperimentProtocolError("formal run requires a clean Git worktree")


def load_schema(name: str) -> dict[str, Any]:
    return json.loads((SCHEMA_ROOT / f"{name}.schema.json").read_text(encoding="utf-8"))


def validate_schema(name: str, value: Mapping[str, Any]) -> None:
    validator = Draft202012Validator(load_schema(name))
    errors = sorted(validator.iter_errors(value), key=lambda item: list(item.path))
    if errors:
        message = "; ".join(error.message for error in errors[:5])
        raise ExperimentProtocolError(f"{name} schema validation failed: {message}")


def prompt_messages(template: str, payload: Mapping[str, Any], schema_name: str) -> list[dict[str, str]]:
    system = (PROMPT_ROOT / template).read_text(encoding="utf-8").strip()
    user = (
        "输出JSON Schema：\n"
        + json.dumps(load_schema(schema_name), ensure_ascii=False, indent=2)
        + "\n\n本次输入：\n"
        + json.dumps(payload, ensure_ascii=False, indent=2)
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def render_messages(messages: Sequence[Mapping[str, str]]) -> str:
    return "\n\n".join(f"## {row['role']}\n\n{row['content']}" for row in messages) + "\n"


def normalize_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "1", "yes", "是"}


def read_news() -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for code, spec in STOCKS.items():
        path = NEWS_ROOT / spec["news"]
        frame = pd.read_csv(path, low_memory=False)
        frame.columns = [str(column).replace("\ufeff", "").replace('"', "") for column in frame.columns]
        id_column = "NewsID" if "NewsID" in frame.columns else "news_id_std"
        frame = frame.rename(columns={id_column: "news_id"})
        frame["news_id"] = frame["news_id"].astype(str).str.replace(r"\.0$", "", regex=True)
        frame["publish_time"] = pd.to_datetime(frame["publish_time"], errors="coerce")
        frame["is_relevant"] = frame["is_relevant"].map(normalize_bool)
        frame["stock_code"] = code
        frame["stock_name"] = spec["name"]
        frames.append(
            frame[
                [
                    "news_id",
                    "publish_time",
                    "title",
                    "event_long",
                    "event_short_spo",
                    "sentiment",
                    "is_relevant",
                    "stock_code",
                    "stock_name",
                ]
            ]
        )
    news = pd.concat(frames, ignore_index=True)
    news = news[news["is_relevant"] & news["publish_time"].notna()].copy()
    news["title"] = news["title"].fillna("").astype(str).str.strip()
    news["event_long"] = news["event_long"].fillna("").astype(str).str.strip()
    news["summary"] = news["event_long"].where(news["event_long"].ne(""), news["title"])
    news["dedupe_key"] = news["news_id"].where(news["news_id"].ne("nan"), news["title"])
    grouped = []
    for _, rows in news.sort_values("publish_time").groupby("dedupe_key", sort=False):
        first = rows.iloc[-1].to_dict()
        first["stock_codes"] = sorted(set(rows["stock_code"].astype(str)))
        first["stock_names"] = sorted(set(rows["stock_name"].astype(str)))
        grouped.append(first)
    return pd.DataFrame(grouped).sort_values(["publish_time", "news_id"]).reset_index(drop=True)


def read_prices() -> tuple[dict[str, pd.DataFrame], dict[str, pd.DataFrame]]:
    all_prices: dict[str, pd.DataFrame] = {}
    target_prices: dict[str, pd.DataFrame] = {}
    for path in sorted(PRICE_ROOT.glob("*_2024_hfq.csv")):
        frame = pd.read_csv(path)
        if not {"日期", "股票代码", "开盘", "收盘"}.issubset(frame.columns):
            continue
        frame["日期"] = pd.to_datetime(frame["日期"], errors="coerce").dt.normalize()
        frame = frame.dropna(subset=["日期", "开盘"]).sort_values("日期").set_index("日期")
        code = str(frame["股票代码"].iloc[0]).replace(".0", "").zfill(6)
        all_prices[code] = frame
        if code in STOCKS:
            target_prices[code] = frame
    missing = sorted(set(STOCKS) - set(target_prices))
    if missing:
        raise ExperimentProtocolError(f"missing target price files: {missing}")
    return target_prices, all_prices


def window_news(news: pd.DataFrame, previous_date: pd.Timestamp, target_date: pd.Timestamp) -> pd.DataFrame:
    start = previous_date + pd.Timedelta(hours=15)
    end = target_date + pd.Timedelta(hours=9, minutes=25)
    return news[(news["publish_time"] > start) & (news["publish_time"] <= end)].copy()


def build_manifest() -> dict[str, Any]:
    news = read_news()
    target_prices, all_prices = read_prices()
    common_dates = sorted(set.intersection(*(set(frame.index) for frame in target_prices.values())))
    tasks = []
    for index in range(1, len(common_dates) - 1):
        previous_date = pd.Timestamp(common_dates[index - 1])
        target_date = pd.Timestamp(common_dates[index])
        next_date = pd.Timestamp(common_dates[index + 1])
        selected = window_news(news, previous_date, target_date)
        if selected.empty:
            continue
        rows = []
        for row in selected.itertuples(index=False):
            rows.append(
                {
                    "news_id": str(row.news_id),
                    "publish_time": pd.Timestamp(row.publish_time).isoformat(),
                    "source_stock_codes": list(row.stock_codes),
                }
            )
        tasks.append(
            {
                "task_id": f"finance_event_{target_date.strftime('%Y%m%d')}",
                "previous_trade_date": previous_date.strftime("%Y-%m-%d"),
                "target_trade_date": target_date.strftime("%Y-%m-%d"),
                "next_trade_date": next_date.strftime("%Y-%m-%d"),
                "news_count": len(rows),
                "news_rows": rows,
            }
        )
    source_files = [NEWS_ROOT / spec["news"] for spec in STOCKS.values()]
    for path in sorted(PRICE_ROOT.glob("*_2024_hfq.csv")):
        columns = set(pd.read_csv(path, nrows=1).columns)
        if {"日期", "股票代码", "开盘", "收盘"}.issubset(columns):
            source_files.append(path)
    source_hashes = {str(path): sha256_file(path) for path in source_files}
    manifest = {
        "protocol_version": PROTOCOL_VERSION,
        "created_at": datetime.now(TZ8).isoformat(),
        "selection_rule": "all common target trading dates with at least one deduplicated relevant news item in (T-1 15:00, T 09:25] and an available T+1 open",
        "stock_codes": sorted(STOCKS),
        "source_hashes": source_hashes,
        "task_count": len(tasks),
        "tasks": tasks,
    }
    atomic_json(MANIFEST_PATH, manifest)
    return manifest


def load_manifest() -> dict[str, Any]:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    if manifest.get("protocol_version") != PROTOCOL_VERSION:
        raise ExperimentProtocolError("manifest protocol version mismatch")
    if manifest.get("task_count") != len(manifest.get("tasks", [])):
        raise ExperimentProtocolError("manifest task_count mismatch")
    for path_text, expected in manifest["source_hashes"].items():
        path = Path(path_text)
        if not path.exists() or sha256_file(path) != expected:
            raise ExperimentProtocolError(f"source hash mismatch: {path}")
    return manifest


class AuditedJsonClient:
    def __init__(
        self,
        *,
        router: ConcurrentSiliconFlowKeyRouter,
        run_root: Path,
        config: ExperimentConfig,
    ) -> None:
        self.router = router
        self.run_root = run_root
        self.config = config
        self.usage_path = run_root / "usage.jsonl"
        self.cache_path = run_root / "cache" / "model_responses.jsonl"
        self._lock = threading.Lock()
        self._request_count = sum(int(row.get("request_count", 0)) for row in read_jsonl(self.usage_path))
        self._cache = {
            row["input_hash"]: row
            for row in read_jsonl(self.cache_path)
            if row.get("status") == "succeeded"
        }
        self._inflight: dict[str, threading.Event] = {}
        self._clients: dict[str, OpenAI] = {}

    @property
    def request_count(self) -> int:
        with self._lock:
            return self._request_count

    def _reserve(self) -> int:
        with self._lock:
            if self._request_count >= self.config.hard_chat_limit:
                raise ChatLimitReached(
                    f"chat hard limit reached: {self._request_count}/{self.config.hard_chat_limit}"
                )
            self._request_count += 1
            return self._request_count

    def _client(self, fingerprint: str, key: str) -> OpenAI:
        with self._lock:
            client = self._clients.get(fingerprint)
            if client is None:
                client = OpenAI(
                    api_key=key,
                    base_url=DEFAULT_BASE_URL,
                    timeout=180.0,
                    max_retries=0,
                    http_client=httpx.Client(timeout=180.0, trust_env=False),
                )
                self._clients[fingerprint] = client
            return client

    def call(
        self,
        *,
        task_id: str,
        role: str,
        method: str | None,
        messages: Sequence[Mapping[str, str]],
        schema_name: str,
        max_tokens: int,
    ) -> CallResult:
        identity = {
            "model": self.config.model_id,
            "temperature": self.config.temperature,
            "seed": self.config.seed,
            "schema": schema_name,
            "messages": list(messages),
        }
        input_hash = sha256_text(canonical_json(identity))
        with self._lock:
            cached = self._cache.get(input_hash)
            event = self._inflight.get(input_hash)
            if cached is None and event is None:
                event = threading.Event()
                self._inflight[input_hash] = event
                producer = True
            else:
                producer = False
        if cached is not None:
            append_jsonl(self.usage_path, {"task_id": task_id, "role": role, "method": method, "input_hash": input_hash, "request_count": 0, "cached": True, "status": "succeeded"})
            return CallResult(cached["parsed"], cached["raw_response"], input_hash, cached["output_hash"], True, 0, None, None, 0.0, 0.0)
        if not producer:
            assert event is not None
            event.wait(timeout=600.0)
            with self._lock:
                cached = self._cache.get(input_hash)
            if cached is None:
                raise ExperimentProtocolError(f"deduplicated call failed: {input_hash}")
            append_jsonl(self.usage_path, {"task_id": task_id, "role": role, "method": method, "input_hash": input_hash, "request_count": 0, "cached": True, "status": "succeeded"})
            return CallResult(cached["parsed"], cached["raw_response"], input_hash, cached["output_hash"], True, 0, None, None, 0.0, 0.0)
        last_error: BaseException | None = None
        try:
            for attempt in range(self.config.max_parse_retries + 1):
                lease = None
                started = time.perf_counter()
                try:
                    with self.router.lease(timeout=300.0) as lease:
                        request_number = self._reserve()
                        response = self._client(lease.fingerprint, lease.api_key).chat.completions.create(
                            model=self.config.model_id,
                            messages=list(messages),
                            temperature=self.config.temperature,
                            seed=self.config.seed,
                            max_tokens=max_tokens,
                            response_format={"type": "json_object"},
                            extra_body={"enable_thinking": False},
                        )
                    latency = time.perf_counter() - started
                    raw = response.choices[0].message.content or ""
                    parsed = json.loads(raw)
                    validate_schema(schema_name, parsed)
                    usage = response.usage
                    prompt_tokens = getattr(usage, "prompt_tokens", None)
                    completion_tokens = getattr(usage, "completion_tokens", None)
                    cost = None
                    if prompt_tokens is not None and completion_tokens is not None:
                        cost = (prompt_tokens * INPUT_CNY_PER_MILLION + completion_tokens * OUTPUT_CNY_PER_MILLION) / 1_000_000
                    output_hash = sha256_text(raw)
                    record = {
                        "task_id": task_id,
                        "role": role,
                        "method": method,
                        "attempt": attempt + 1,
                        "input_hash": input_hash,
                        "output_hash": output_hash,
                        "request_number": request_number,
                        "request_count": 1,
                        "cached": False,
                        "status": "succeeded",
                        "key_fingerprint": lease.fingerprint if lease else None,
                        "model": self.config.model_id,
                        "temperature": self.config.temperature,
                        "prompt_tokens": prompt_tokens,
                        "completion_tokens": completion_tokens,
                        "latency_seconds": round(latency, 6),
                        "cost_cny": cost,
                    }
                    append_jsonl(self.usage_path, record)
                    cache_record = {"input_hash": input_hash, "output_hash": output_hash, "raw_response": raw, "parsed": parsed, "status": "succeeded"}
                    append_jsonl(self.cache_path, cache_record)
                    with self._lock:
                        self._cache[input_hash] = cache_record
                    return CallResult(parsed, raw, input_hash, output_hash, False, 1, prompt_tokens, completion_tokens, latency, cost)
                except APIStatusError as error:
                    status_code = getattr(error, "status_code", None)
                    if lease is not None and status_code == 402:
                        self.router.mark_balance_exhausted(lease)
                    if lease is not None and status_code == 429:
                        self.router.mark_rate_limited(lease)
                    last_error = error
                    append_jsonl(self.usage_path, {"task_id": task_id, "role": role, "method": method, "attempt": attempt + 1, "input_hash": input_hash, "request_count": 1, "cached": False, "status": "failed", "status_code": status_code, "error_type": type(error).__name__, "key_fingerprint": lease.fingerprint if lease else None, "latency_seconds": round(time.perf_counter() - started, 6)})
                    if status_code not in {402, 429, 500, 502, 503, 504}:
                        break
                except (APIConnectionError, json.JSONDecodeError, ExperimentProtocolError) as error:
                    last_error = error
                    append_jsonl(self.usage_path, {"task_id": task_id, "role": role, "method": method, "attempt": attempt + 1, "input_hash": input_hash, "request_count": 1, "cached": False, "status": "failed", "error_type": type(error).__name__, "key_fingerprint": lease.fingerprint if lease else None, "latency_seconds": round(time.perf_counter() - started, 6)})
                if attempt < self.config.max_parse_retries:
                    time.sleep(min(2 ** attempt, 4))
            raise ExperimentProtocolError(f"{role} call failed after retries: {type(last_error).__name__}") from last_error
        finally:
            with self._lock:
                waiting = self._inflight.pop(input_hash, None)
                if waiting is not None:
                    waiting.set()


def save_call(directory: Path, stem: str, messages: Sequence[Mapping[str, str]], result: CallResult) -> None:
    atomic_text(directory / f"{stem}_prompt.md", render_messages(messages))
    atomic_text(directory / f"{stem}_response.md", result.raw_response + "\n")
    atomic_json(directory / f"{stem}_result.json", asdict(result))


def task_directory(run_root: Path, task: Mapping[str, Any]) -> Path:
    return run_root / "tasks" / str(task["target_trade_date"])


def task_news_snapshot(task: Mapping[str, Any], news: pd.DataFrame) -> list[dict[str, Any]]:
    allowed = {str(row["news_id"]) for row in task["news_rows"]}
    selected = news[news["news_id"].astype(str).isin(allowed)].sort_values("publish_time").copy()
    records: list[dict[str, Any]] = []
    for row in selected.itertuples(index=False):
        records.append(
            {
                "news_id": str(row.news_id),
                "publish_time": pd.Timestamp(row.publish_time).isoformat(),
                "title": str(row.title),
                "summary": str(row.summary),
                "source_stock_codes": list(row.stock_codes),
                "source_stock_names": list(row.stock_names),
            }
        )
    if len(records) > MAX_NEWS_PER_DAY:
        records = records[-MAX_NEWS_PER_DAY:]
    while records and len(canonical_json(records)) > MAX_NEWS_CHARS:
        records.pop(0)
    return records


def validate_extracted_events(
    task: Mapping[str, Any], news_rows: Sequence[Mapping[str, Any]], parsed: Mapping[str, Any]
) -> list[dict[str, Any]]:
    known_news = {str(row["news_id"]) for row in news_rows}
    target_date = str(task["target_trade_date"])
    events: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for row in parsed["events"]:
        source_ids = [str(value) for value in row["source_news_ids"]]
        if not set(source_ids).issubset(known_news):
            raise ExperimentProtocolError("event extraction cited an unknown news_id")
        event_id = "evt_" + sha256_text(
            canonical_json([target_date, row["name"], sorted(source_ids)])
        )[:16]
        if event_id in seen_ids:
            raise ExperimentProtocolError("event extraction produced duplicate events")
        seen_ids.add(event_id)
        events.append(
            {
                "event_id": event_id,
                "event_date": target_date,
                "name": row["name"].strip(),
                "summary": row["summary"].strip(),
                "source_news_ids": source_ids,
                "importance": float(row["importance"]),
                "sentiment": row["sentiment"],
                "basis": row["basis"].strip(),
                "available_at": f"{target_date}T09:25:00+08:00",
            }
        )
    return events


def update_progress(run_root: Path, *, stage: str, completed: int, total: int, status: str = "running") -> None:
    usage = read_jsonl(run_root / "usage.jsonl")
    atomic_json(
        run_root / "progress.json",
        {
            "protocol_version": PROTOCOL_VERSION,
            "stage": stage,
            "status": status,
            "completed": completed,
            "total": total,
            "progress_fraction": completed / total if total else 1.0,
            "provider_requests": sum(int(row.get("request_count", 0)) for row in usage),
            "updated_at": datetime.now(TZ8).isoformat(),
        },
    )


def record_failure(run_root: Path, task: Mapping[str, Any], stage: str, error: BaseException) -> None:
    append_jsonl(
        run_root / "failures.jsonl",
        {
            "task_id": task["task_id"],
            "target_trade_date": task["target_trade_date"],
            "stage": stage,
            "error_type": type(error).__name__,
            "error_message": str(error),
            "occurred_at": datetime.now(TZ8).isoformat(),
        },
    )


def extract_one_day(
    task: Mapping[str, Any], news: pd.DataFrame, run_root: Path, client: AuditedJsonClient
) -> bool:
    directory = task_directory(run_root, task) / "event_extraction"
    final_path = directory / "events.json"
    if final_path.exists():
        return True
    news_rows = task_news_snapshot(task, news)
    atomic_json(directory / "news_snapshot.json", {"news": news_rows})
    payload = {
        "target_trade_date": task["target_trade_date"],
        "window_start_exclusive": f"{task['previous_trade_date']}T15:00:00+08:00",
        "window_end_inclusive": f"{task['target_trade_date']}T09:25:00+08:00",
        "target_stocks": [{"stock_code": code, "stock_name": spec["name"]} for code, spec in STOCKS.items()],
        "news": news_rows,
    }
    messages = prompt_messages(
        "daily_event_extraction_v1.md", payload, "daily_event_extraction"
    )
    result = client.call(
        task_id=task["task_id"],
        role="daily_event_extraction",
        method=None,
        messages=messages,
        schema_name="daily_event_extraction",
        max_tokens=2400,
    )
    events = validate_extracted_events(task, news_rows, result.parsed)
    save_call(directory, "event_extraction", messages, result)
    atomic_json(final_path, {"events": events})
    append_jsonl(
        run_root / "stage_progress" / "event_extraction.jsonl",
        {"task_id": task["task_id"], "target_trade_date": task["target_trade_date"], "completed_at": datetime.now(TZ8).isoformat()},
    )
    return True


def run_extraction_stage(
    tasks: Sequence[Mapping[str, Any]], news: pd.DataFrame, run_root: Path, client: AuditedJsonClient
) -> None:
    completed = sum(
        (task_directory(run_root, task) / "event_extraction" / "events.json").exists()
        for task in tasks
    )
    update_progress(run_root, stage="event_extraction", completed=completed, total=len(tasks))
    pending = [
        task
        for task in tasks
        if not (task_directory(run_root, task) / "event_extraction" / "events.json").exists()
    ]
    with ThreadPoolExecutor(max_workers=client.config.max_concurrency) as executor:
        futures = {
            executor.submit(extract_one_day, task, news, run_root, client): task
            for task in pending
        }
        for future in as_completed(futures):
            task = futures[future]
            try:
                future.result()
            except Exception as error:  # preserve the failed task and continue independent dates
                record_failure(run_root, task, "event_extraction", error)
            completed += 1
            update_progress(run_root, stage="event_extraction", completed=completed, total=len(tasks))


def event_features(text: str) -> set[str]:
    normalized = re.sub(r"\s+", "", text.lower())
    features = set(re.findall(r"[a-z0-9]{2,}|[\u4e00-\u9fff]{2,}", normalized))
    chinese = "".join(re.findall(r"[\u4e00-\u9fff]", normalized))
    features.update(chinese[index : index + 2] for index in range(max(0, len(chinese) - 1)))
    return features


def event_similarity(left: Mapping[str, Any], right: Mapping[str, Any]) -> float:
    left_features = event_features(f"{left['name']} {left['summary']}")
    right_features = event_features(f"{right['name']} {right['summary']}")
    if not left_features or not right_features:
        return 0.0
    return len(left_features & right_features) / len(left_features | right_features)


def link_candidates(
    current_events: Sequence[Mapping[str, Any]], historical_events: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    if not historical_events:
        return []
    selected: dict[str, tuple[float, Mapping[str, Any]]] = {}
    recent = sorted(historical_events, key=lambda row: row["event_date"], reverse=True)[:12]
    for row in recent:
        selected[row["event_id"]] = (0.0, row)
    for current in current_events:
        ranked = sorted(
            (
                (event_similarity(current, history), history)
                for history in historical_events
            ),
            key=lambda item: (item[0], item[1]["event_date"]),
            reverse=True,
        )[:24]
        for score, row in ranked:
            previous = selected.get(row["event_id"])
            if previous is None or score > previous[0]:
                selected[row["event_id"]] = (score, row)
    ranked_selected = sorted(
        selected.values(), key=lambda item: (item[0], item[1]["event_date"]), reverse=True
    )[:MAX_LINK_CANDIDATES]
    return [
        {
            "event_id": row["event_id"],
            "event_date": row["event_date"],
            "event_chain_id": row.get("event_chain_id"),
            "name": row["name"],
            "summary": row["summary"],
        }
        for _, row in ranked_selected
    ]


def validate_links(
    current_events: Sequence[Mapping[str, Any]],
    candidates: Sequence[Mapping[str, Any]],
    parsed: Mapping[str, Any],
) -> list[dict[str, Any]]:
    current_ids = {row["event_id"] for row in current_events}
    candidate_ids = {row["event_id"] for row in candidates}
    links = parsed["links"]
    if {row["current_event_id"] for row in links} != current_ids or len(links) != len(current_ids):
        raise ExperimentProtocolError("event-link output must cover each current event exactly once")
    normalized = []
    for row in links:
        related_ids = [str(value) for value in row["related_event_ids"]]
        if not set(related_ids).issubset(candidate_ids):
            raise ExperimentProtocolError("event-link output cited an unknown historical event")
        if bool(row["related"]) != bool(related_ids):
            raise ExperimentProtocolError("related flag and related_event_ids disagree")
        normalized.append(
            {
                "current_event_id": row["current_event_id"],
                "related": bool(row["related"]),
                "related_event_ids": related_ids,
                "evidence": row["evidence"].strip(),
            }
        )
    return normalized


def apply_links(
    events: list[dict[str, Any]],
    links: Sequence[Mapping[str, Any]],
    event_to_chain: dict[str, str],
) -> None:
    by_id = {row["event_id"]: row for row in events}
    for link in links:
        historical_chains = [
            event_to_chain[event_id]
            for event_id in link["related_event_ids"]
            if event_id in event_to_chain
        ]
        if historical_chains:
            chain_id = Counter(historical_chains).most_common(1)[0][0]
        else:
            chain_id = "chain_" + sha256_text(link["current_event_id"])[:14]
        event_id = link["current_event_id"]
        event_to_chain[event_id] = chain_id
        by_id[event_id]["event_chain_id"] = chain_id
        by_id[event_id]["link_evidence"] = link["evidence"]


def run_link_stage(
    tasks: Sequence[Mapping[str, Any]], run_root: Path, client: AuditedJsonClient
) -> None:
    historical: list[dict[str, Any]] = []
    event_to_chain: dict[str, str] = {}
    completed = 0
    update_progress(run_root, stage="event_linking", completed=0, total=len(tasks))
    for task in tasks:
        directory = task_directory(run_root, task)
        event_path = directory / "event_extraction" / "events.json"
        if not event_path.exists():
            raise ExperimentProtocolError(
                f"event extraction missing before sequential linking: {task['target_trade_date']}"
            )
        events = json.loads(event_path.read_text(encoding="utf-8"))["events"]
        link_directory = directory / "event_linking"
        link_path = link_directory / "event_links.json"
        linked_events_path = link_directory / "linked_events.json"
        newly_completed = not linked_events_path.exists()
        if link_path.exists():
            links = json.loads(link_path.read_text(encoding="utf-8"))["links"]
        elif not events:
            links = []
            atomic_json(link_path, {"links": links})
        elif not historical:
            links = [
                {
                    "current_event_id": row["event_id"],
                    "related": False,
                    "related_event_ids": [],
                    "evidence": "此前尚无历史事件，建立新事件链。",
                }
                for row in events
            ]
            atomic_json(link_path, {"links": links})
        else:
            candidates = link_candidates(events, historical)
            payload = {
                "target_trade_date": task["target_trade_date"],
                "current_events": [
                    {"event_id": row["event_id"], "name": row["name"], "summary": row["summary"]}
                    for row in events
                ],
                "candidate_historical_events": candidates,
            }
            atomic_json(link_directory / "candidate_history.json", payload)
            messages = prompt_messages("event_link_v1.md", payload, "event_link_batch")
            try:
                result = client.call(
                    task_id=task["task_id"],
                    role="event_linking",
                    method=None,
                    messages=messages,
                    schema_name="event_link_batch",
                    max_tokens=2400,
                )
                links = validate_links(events, candidates, result.parsed)
                save_call(link_directory, "event_linking", messages, result)
                atomic_json(link_path, {"links": links})
            except Exception as error:
                record_failure(run_root, task, "event_linking", error)
                raise
        apply_links(events, links, event_to_chain)
        atomic_json(linked_events_path, {"events": events})
        if newly_completed:
            append_jsonl(
                run_root / "stage_progress" / "event_linking.jsonl",
                {"task_id": task["task_id"], "target_trade_date": task["target_trade_date"], "completed_at": datetime.now(TZ8).isoformat()},
            )
        historical.extend(events)
        completed += 1
        update_progress(run_root, stage="event_linking", completed=completed, total=len(tasks))
    lines = []
    for task in tasks:
        path = task_directory(run_root, task) / "event_linking" / "linked_events.json"
        if path.exists():
            lines.extend(json.loads(path.read_text(encoding="utf-8"))["events"])
    atomic_text(
        run_root / "events.jsonl",
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in lines),
    )


def market_context(
    task: Mapping[str, Any], target_prices: Mapping[str, pd.DataFrame], all_prices: Mapping[str, pd.DataFrame]
) -> dict[str, Any]:
    target_date = pd.Timestamp(task["target_trade_date"])
    previous_date = pd.Timestamp(task["previous_trade_date"])
    stock_rows = []
    for code, spec in STOCKS.items():
        frame = target_prices[code]
        history = frame.loc[frame.index <= previous_date].tail(6).copy()
        history["close_return"] = history["收盘"].pct_change()
        points = [
            {
                "date": index.strftime("%Y-%m-%d"),
                "close_return_pct": None if pd.isna(row["close_return"]) else round(float(row["close_return"]) * 100, 4),
                "turnover_pct": None if pd.isna(row.get("换手率")) else round(float(row["换手率"]), 4),
            }
            for index, row in history.tail(5).iterrows()
        ]
        stock_rows.append({"stock_code": code, "stock_name": spec["name"], "prior_trading_days": points})
    benchmark_points = []
    dates = sorted(
        {
            date
            for frame in all_prices.values()
            for date in frame.index
            if date <= previous_date
        }
    )[-5:]
    for date_value in dates:
        daily_returns = []
        for frame in all_prices.values():
            if date_value not in frame.index:
                continue
            location = frame.index.get_loc(date_value)
            if not isinstance(location, int) or location <= 0:
                continue
            previous_close = float(frame.iloc[location - 1]["收盘"])
            current_close = float(frame.iloc[location]["收盘"])
            if previous_close:
                daily_returns.append(current_close / previous_close - 1)
        benchmark_points.append(
            {
                "date": pd.Timestamp(date_value).strftime("%Y-%m-%d"),
                "equal_weight_close_return_pct": round(sum(daily_returns) / len(daily_returns) * 100, 4) if daily_returns else None,
                "constituent_count": len(daily_returns),
            }
        )
    return {
        "information_cutoff": f"{target_date.strftime('%Y-%m-%d')}T09:25:00+08:00",
        "target_stock_history": stock_rows,
        "local_equal_weight_market_history": benchmark_points,
    }


def load_linked_events(tasks: Sequence[Mapping[str, Any]], run_root: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for task in tasks:
        path = task_directory(run_root, task) / "event_linking" / "linked_events.json"
        if path.exists():
            rows.extend(json.loads(path.read_text(encoding="utf-8"))["events"])
    return rows


def event_view(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "event_id": row["event_id"],
        "event_chain_id": row.get("event_chain_id"),
        "event_date": row["event_date"],
        "name": row["name"],
        "summary": row["summary"],
        "importance": row["importance"],
        "sentiment": row["sentiment"],
    }


def related_history_for_date(
    current: Sequence[Mapping[str, Any]], all_events: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    if not current:
        return []
    current_ids = {row["event_id"] for row in current}
    current_date = min(pd.Timestamp(row["event_date"]) for row in current)
    chain_ids = {row.get("event_chain_id") for row in current if row.get("event_chain_id")}
    history = [
        row
        for row in all_events
        if row.get("event_chain_id") in chain_ids
        and row["event_id"] not in current_ids
        and pd.Timestamp(row["event_date"]) < current_date
    ]
    history.sort(key=lambda row: (row["event_date"], row["event_id"]))
    return [event_view(row) for row in history[-MAX_CHAIN_HISTORY_EVENTS:]]


def unrelated_history_for_date(
    related_history: Sequence[Mapping[str, Any]],
    current: Sequence[Mapping[str, Any]],
    all_events: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    if not related_history or not current:
        return []
    current_date = min(pd.Timestamp(row["event_date"]) for row in current)
    excluded_chains = {row.get("event_chain_id") for row in current}
    pool = [
        row
        for row in all_events
        if pd.Timestamp(row["event_date"]) < current_date
        and row.get("event_chain_id") not in excluded_chains
    ]
    selected: list[Mapping[str, Any]] = []
    used: set[str] = set()
    for reference in related_history:
        reference_date = pd.Timestamp(reference["event_date"])
        reference_length = len(reference["summary"])
        candidates = [row for row in pool if row["event_id"] not in used]
        if not candidates:
            break
        chosen = min(
            candidates,
            key=lambda row: (
                abs((pd.Timestamp(row["event_date"]) - reference_date).days),
                abs(len(row["summary"]) - reference_length),
                row["event_id"],
            ),
        )
        used.add(chosen["event_id"])
        selected.append(chosen)
    target_tokens = event_context_tokens(related_history)
    remaining_pool = [row for row in pool if row["event_id"] not in used]
    while event_context_tokens([event_view(row) for row in selected]) < target_tokens * 0.95 and remaining_pool:
        remaining = target_tokens - event_context_tokens([event_view(row) for row in selected])
        chosen = min(
            remaining_pool,
            key=lambda row: (abs(event_context_tokens([event_view(row)]) - remaining), row["event_id"]),
        )
        selected.append(chosen)
        used.add(chosen["event_id"])
        remaining_pool = [row for row in remaining_pool if row["event_id"] != chosen["event_id"]]
    selected.sort(key=lambda row: (row["event_date"], row["event_id"]))
    return fit_history_token_budget([event_view(row) for row in selected], target_tokens)


def trim_event_context(events: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    rows = [dict(row) for row in events]
    while rows and len(canonical_json(rows)) > MAX_EVENT_CONTEXT_CHARS:
        rows.pop(0)
    return rows


def event_context_tokens(events: Sequence[Mapping[str, Any]]) -> int:
    return fixed_token_count(canonical_json(list(events)))


def fit_history_token_budget(events: Sequence[Mapping[str, Any]], target_tokens: int) -> list[dict[str, Any]]:
    rows = [dict(row) for row in events]
    if target_tokens <= 0:
        return []
    while len(rows) > 1 and event_context_tokens(rows) > target_tokens * 1.05:
        rows.pop(0)
    if rows and event_context_tokens(rows) > target_tokens * 1.05:
        original = str(rows[0]["summary"])
        low, high = 1, len(original)
        best = original[:1]
        while low <= high:
            middle = (low + high) // 2
            rows[0]["summary"] = original[:middle]
            if event_context_tokens(rows) <= target_tokens:
                best = rows[0]["summary"]
                low = middle + 1
            else:
                high = middle - 1
        rows[0]["summary"] = best
    return rows


def prediction_payloads(
    task: Mapping[str, Any],
    current: Sequence[Mapping[str, Any]],
    all_events: Sequence[Mapping[str, Any]],
    context: Mapping[str, Any],
) -> dict[str, dict[str, Any]]:
    related = trim_event_context(related_history_for_date(current, all_events))
    unrelated = trim_event_context(unrelated_history_for_date(related, current, all_events))
    base = {
        "target_trade_date": task["target_trade_date"],
        "prediction_horizon": "target-date open to next-trading-date open",
        "relative_benchmark": "equal-weight open-to-open return of all locally available 2024 stock price files",
        "target_stocks": [{"stock_code": code, "stock_name": spec["name"]} for code, spec in STOCKS.items()],
        "market_context": context,
    }
    current_views = trim_event_context([event_view(row) for row in current])
    payloads = {
        "market_only": {**base, "current_events": [], "historical_events": [], "historical_event_tokens": 0},
        "isolated_current_event": {**base, "current_events": current_views, "historical_events": [], "historical_event_tokens": 0},
        "unrelated_history_control": {**base, "current_events": current_views, "historical_events": unrelated, "historical_event_tokens": event_context_tokens(unrelated)},
        "related_event_chain": {**base, "current_events": current_views, "historical_events": related, "historical_event_tokens": event_context_tokens(related)},
    }
    return payloads


def validate_predictions(parsed: Mapping[str, Any]) -> list[dict[str, Any]]:
    predictions = [dict(row) for row in parsed["predictions"]]
    by_code = {row["stock_code"]: row for row in predictions}
    if set(by_code) != set(STOCKS) or len(predictions) != len(STOCKS):
        raise ExperimentProtocolError("prediction output must contain both target stocks exactly once")
    for code, row in by_code.items():
        if row["stock_name"] != STOCKS[code]["name"]:
            raise ExperimentProtocolError("prediction stock_code and stock_name mismatch")
    return [by_code[code] for code in sorted(STOCKS)]


def call_prediction(
    task: Mapping[str, Any], method: str, payload: Mapping[str, Any], run_root: Path, client: AuditedJsonClient
) -> bool:
    directory = task_directory(run_root, task) / "predictions" / method
    final_path = directory / "prediction.json"
    if final_path.exists():
        return True
    atomic_json(directory / "input.json", payload)
    messages = prompt_messages("stock_prediction_v1.md", payload, "stock_direction_predictions")
    result = client.call(
        task_id=task["task_id"],
        role="stock_prediction",
        method=method,
        messages=messages,
        schema_name="stock_direction_predictions",
        max_tokens=1200,
    )
    predictions = validate_predictions(result.parsed)
    save_call(directory, "prediction", messages, result)
    atomic_json(final_path, {"predictions": predictions})
    append_jsonl(
        run_root / "stage_progress" / "predictions.jsonl",
        {"task_id": task["task_id"], "target_trade_date": task["target_trade_date"], "method": method, "completed_at": datetime.now(TZ8).isoformat()},
    )
    return True


def run_prediction_stage(
    tasks: Sequence[Mapping[str, Any]],
    run_root: Path,
    client: AuditedJsonClient,
    target_prices: Mapping[str, pd.DataFrame],
    all_prices: Mapping[str, pd.DataFrame],
) -> None:
    all_events = load_linked_events(tasks, run_root)
    jobs = []
    for task in tasks:
        linked_path = task_directory(run_root, task) / "event_linking" / "linked_events.json"
        if not linked_path.exists():
            continue
        current = json.loads(linked_path.read_text(encoding="utf-8"))["events"]
        context = market_context(task, target_prices, all_prices)
        atomic_json(task_directory(run_root, task) / "market_context.json", context)
        payloads = prediction_payloads(task, current, all_events, context)
        for method, payload in payloads.items():
            final_path = task_directory(run_root, task) / "predictions" / method / "prediction.json"
            if not final_path.exists():
                jobs.append((task, method, payload))
    total = len(tasks) * len(METHODS)
    completed = total - len(jobs)
    update_progress(run_root, stage="prediction", completed=completed, total=total)
    with ThreadPoolExecutor(max_workers=client.config.max_concurrency) as executor:
        futures = {
            executor.submit(call_prediction, task, method, payload, run_root, client): (task, method)
            for task, method, payload in jobs
        }
        for future in as_completed(futures):
            task, method = futures[future]
            try:
                future.result()
            except Exception as error:
                record_failure(run_root, task, f"prediction:{method}", error)
            completed += 1
            update_progress(run_root, stage="prediction", completed=completed, total=total)


def open_to_open(frame: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> float | None:
    if start not in frame.index or end not in frame.index:
        return None
    start_open = float(frame.loc[start, "开盘"])
    end_open = float(frame.loc[end, "开盘"])
    if start_open == 0:
        return None
    return end_open / start_open - 1


def evaluate_predictions(
    tasks: Sequence[Mapping[str, Any]],
    run_root: Path,
    target_prices: Mapping[str, pd.DataFrame],
    all_prices: Mapping[str, pd.DataFrame],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for task in tasks:
        target_date = pd.Timestamp(task["target_trade_date"])
        next_date = pd.Timestamp(task["next_trade_date"])
        universe_returns = [
            value
            for frame in all_prices.values()
            if (value := open_to_open(frame, target_date, next_date)) is not None
        ]
        benchmark = sum(universe_returns) / len(universe_returns) if universe_returns else None
        for method in METHODS:
            path = task_directory(run_root, task) / "predictions" / method / "prediction.json"
            if not path.exists():
                continue
            for prediction in json.loads(path.read_text(encoding="utf-8"))["predictions"]:
                code = prediction["stock_code"]
                raw_return = open_to_open(target_prices[code], target_date, next_date)
                excess_return = raw_return - benchmark if raw_return is not None and benchmark is not None else None
                raw_direction = "上涨" if raw_return is not None and raw_return > 0 else "下跌" if raw_return is not None and raw_return < 0 else "持平"
                excess_direction = "上涨" if excess_return is not None and excess_return > 0 else "下跌" if excess_return is not None and excess_return < 0 else "持平"
                row = {
                    "task_id": task["task_id"],
                    "target_trade_date": task["target_trade_date"],
                    "next_trade_date": task["next_trade_date"],
                    "method": method,
                    **prediction,
                    "raw_open_to_open_return": raw_return,
                    "benchmark_open_to_open_return": benchmark,
                    "benchmark_constituent_count": len(universe_returns),
                    "excess_open_to_open_return": excess_return,
                    "actual_raw_direction": raw_direction,
                    "actual_excess_direction": excess_direction,
                    "raw_correct": None if raw_direction == "持平" else prediction["direction"] == raw_direction,
                    "excess_correct": None if excess_direction == "持平" else prediction["direction"] == excess_direction,
                }
                rows.append(row)
                atomic_json(task_directory(run_root, task) / "predictions" / method / f"metrics_{code}.json", row)
    atomic_text(
        run_root / "predictions.jsonl",
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
    )
    return rows


def percentage(numerator: int, denominator: int) -> str:
    return f"{numerator / denominator * 100:.2f}%" if denominator else "NA"


def make_report(
    manifest: Mapping[str, Any], run_root: Path, rows: Sequence[Mapping[str, Any]]
) -> str:
    usage = read_jsonl(run_root / "usage.jsonl")
    events = read_jsonl(run_root / "events.jsonl")
    methods = {}
    for method in METHODS:
        selected = [row for row in rows if row["method"] == method]
        raw_valid = [row for row in selected if row["raw_correct"] is not None]
        excess_valid = [row for row in selected if row["excess_correct"] is not None]
        methods[method] = {
            "n": len(selected),
            "raw_correct": sum(bool(row["raw_correct"]) for row in raw_valid),
            "raw_n": len(raw_valid),
            "excess_correct": sum(bool(row["excess_correct"]) for row in excess_valid),
            "excess_n": len(excess_valid),
            "mean_confidence": sum(float(row["confidence"]) for row in selected) / len(selected) if selected else None,
        }
    by_key = {(row["target_trade_date"], row["stock_code"], row["method"]): row for row in rows}
    comparisons = {}
    for left, right, name in (
        ("related_event_chain", "isolated_current_event", "相关事件链 vs 孤立当日事件"),
        ("related_event_chain", "unrelated_history_control", "相关事件链 vs 等数量无关历史"),
        ("isolated_current_event", "market_only", "孤立当日事件 vs 市场信息"),
    ):
        beneficial = harmful = unchanged = 0
        for date_value, code, _ in {(key[0], key[1], "") for key in by_key}:
            a = by_key.get((date_value, code, left))
            b = by_key.get((date_value, code, right))
            if not a or not b or a["excess_correct"] is None or b["excess_correct"] is None:
                continue
            if bool(a["excess_correct"]) and not bool(b["excess_correct"]):
                beneficial += 1
            elif not bool(a["excess_correct"]) and bool(b["excess_correct"]):
                harmful += 1
            else:
                unchanged += 1
        comparisons[name] = (beneficial, harmful, unchanged)
    succeeded_usage = [row for row in usage if row.get("status") == "succeeded"]
    provider_rows = [row for row in succeeded_usage if int(row.get("request_count", 0)) == 1]
    prompt_tokens = sum(int(row.get("prompt_tokens") or 0) for row in provider_rows)
    completion_tokens = sum(int(row.get("completion_tokens") or 0) for row in provider_rows)
    cost = sum(float(row.get("cost_cny") or 0.0) for row in provider_rows)
    failures = read_jsonl(run_root / "failures.jsonl")
    lines = [
        "# 金融新闻事件链时序对照全量先导实验",
        "",
        f"- 协议：`{PROTOCOL_VERSION}`",
        f"- 提交：`{current_commit()}`",
        f"- 冻结交易日：{manifest['task_count']}",
        f"- 事件数：{len(events)}",
        f"- 完成预测行：{len(rows)}（交易日×2只股票×完成条件）",
        "- 主标签：目标日开盘至下一交易日开盘的本地股票池等权超额收益方向",
        "",
        "## 四种条件",
        "",
        "| 条件 | 样本数 | 原始方向正确率 | 超额方向正确率 | 平均置信度 |",
        "|---|---:|---:|---:|---:|",
    ]
    for method in METHODS:
        value = methods[method]
        mean_confidence = "NA" if value["mean_confidence"] is None else f"{value['mean_confidence']:.4f}"
        lines.append(
            f"| {method} | {value['n']} | {percentage(value['raw_correct'], value['raw_n'])} | {percentage(value['excess_correct'], value['excess_n'])} | {mean_confidence} |"
        )
    lines.extend(["", "## 配对变化", "", "| 比较 | 错误转正确 | 正确转错误 | 正确性不变 |", "|---|---:|---:|---:|"])
    for name, values in comparisons.items():
        lines.append(f"| {name} | {values[0]} | {values[1]} | {values[2]} |")
    lines.extend(
        [
            "",
            "## 调用与成本",
            "",
            f"- Provider请求：{sum(int(row.get('request_count', 0)) for row in usage)}",
            f"- 缓存命中：{sum(bool(row.get('cached')) for row in succeeded_usage)}",
            f"- 输入tokens：{prompt_tokens}",
            f"- 输出tokens：{completion_tokens}",
            f"- 记录费用：{cost:.6f}元",
            f"- 失败记录：{len(failures)}",
            "",
            "## 论证职责",
            "",
            "- 相关事件链与孤立当日事件的配对差异，检验跨日相关信息是否改变事件驱动预测。",
            "- 相关事件链与等数量无关历史的配对差异，区分事件关系价值与额外上下文效应。",
            "- 当日事件与市场信息条件的配对差异，检验同日事件提取本身的作用。",
            "- 原始方向与本地等权超额方向分别报告，用于区分市场共同波动和个股相对变化。",
            "",
        ]
    )
    return "\n".join(lines)


def validate_local_artifacts() -> dict[str, Any]:
    for name in ("daily_event_extraction", "event_link_batch", "stock_direction_predictions"):
        Draft202012Validator.check_schema(load_schema(name))
    for name in ("daily_event_extraction_v1.md", "event_link_v1.md", "stock_prediction_v1.md"):
        if not (PROMPT_ROOT / name).read_text(encoding="utf-8").strip():
            raise ExperimentProtocolError(f"empty prompt: {name}")
    news = read_news()
    target_prices, all_prices = read_prices()
    return {
        "news_rows": len(news),
        "target_price_files": len(target_prices),
        "benchmark_price_files": len(all_prices),
        "manifest_exists": MANIFEST_PATH.exists(),
    }


def probe_key_pool(path: Path) -> dict[str, Any]:
    rows = []
    session = requests.Session()
    session.trust_env = False
    for key in dict.fromkeys(load_siliconflow_keys(path)):
        fingerprint = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
        started = time.perf_counter()
        try:
            response = session.get(
                f"{DEFAULT_BASE_URL}/models",
                headers={"Authorization": f"Bearer {key}"},
                timeout=15.0,
            )
            status_code = response.status_code
            status = "usable" if status_code == 200 else "unusable" if status_code in {401, 402, 403} else "indeterminate"
            error_type = None
        except requests.RequestException as error:
            status_code = None
            status = "indeterminate"
            error_type = type(error).__name__
        rows.append(
            {
                "key_fingerprint": fingerprint,
                "status": status,
                "status_code": status_code,
                "error_type": error_type,
                "latency_seconds": round(time.perf_counter() - started, 6),
            }
        )
    result = {
        "checked_at": datetime.now(TZ8).isoformat(),
        "usable": sum(row["status"] == "usable" for row in rows),
        "unusable": sum(row["status"] == "unusable" for row in rows),
        "indeterminate": sum(row["status"] == "indeterminate" for row in rows),
        "keys": rows,
    }
    atomic_json(ROOT / ".local" / "finance_event_chain_key_probe.json", result)
    return result


def direct_key_probe(key: str) -> bool:
    session = requests.Session()
    session.trust_env = False
    response = session.get(
        f"{DEFAULT_BASE_URL}/models",
        headers={"Authorization": f"Bearer {key}"},
        timeout=15.0,
    )
    if response.status_code in {401, 402, 403}:
        return False
    if response.status_code != 200:
        raise ExperimentProtocolError(
            f"SiliconFlow key probe returned HTTP {response.status_code}"
        )
    return True


def initialize_run(manifest: Mapping[str, Any], run_root: Path) -> ExperimentConfig:
    task_count = int(manifest["task_count"])
    normal_calls = task_count * 6
    hard_limit = math.ceil(normal_calls * 1.2) + 10
    config = ExperimentConfig(
        protocol_version=PROTOCOL_VERSION,
        model_id=MODEL_ID,
        temperature=TEMPERATURE,
        seed=SEED,
        max_concurrency=MAX_CONCURRENCY,
        max_parse_retries=MAX_PARSE_RETRIES,
        max_events_per_day=MAX_EVENTS_PER_DAY,
        max_news_per_day=MAX_NEWS_PER_DAY,
        max_news_chars=MAX_NEWS_CHARS,
        max_link_candidates=MAX_LINK_CANDIDATES,
        max_chain_history_events=MAX_CHAIN_HISTORY_EVENTS,
        max_event_context_chars=MAX_EVENT_CONTEXT_CHARS,
        normal_chat_calls=normal_calls,
        hard_chat_limit=hard_limit,
        benchmark_definition="equal-weight open-to-open return of locally available *_2024_hfq.csv stock files containing date, stock code, open and close fields",
        prediction_horizon="target-date open to next-trading-date open",
        prompt_versions={
            "event_extraction": "daily_event_extraction_v1",
            "event_link": "event_link_v1",
            "prediction": "stock_prediction_v1",
        },
        source_root=str(SOURCE_ROOT),
        source_hashes=manifest["source_hashes"],
    )
    run_root.mkdir(parents=True, exist_ok=True)
    commit_path = run_root / "git_commit.txt"
    if commit_path.exists() and commit_path.read_text(encoding="utf-8").strip() != current_commit():
        raise ExperimentProtocolError("run directory belongs to another Git commit")
    atomic_text(commit_path, current_commit() + "\n")
    atomic_text(run_root / "protocol_version.txt", PROTOCOL_VERSION + "\n")
    atomic_json(run_root / "config.json", asdict(config))
    atomic_json(run_root / "manifest.json", manifest)
    return config


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the full two-stock temporal financial-event-chain pilot")
    parser.add_argument("--prepare-manifest", action="store_true")
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--probe-only", action="store_true")
    parser.add_argument("--stage", choices=("all", "extract", "link", "predict", "report"), default="all")
    parser.add_argument("--key-pool", type=Path, default=ROOT / ".local" / "siliconflow_api_keys.txt")
    parser.add_argument("--run-root", type=Path)
    args = parser.parse_args()

    validation = validate_local_artifacts()
    if args.prepare_manifest:
        manifest = build_manifest()
        print(json.dumps({"validation": validation, "manifest_tasks": manifest["task_count"], "manifest": str(MANIFEST_PATH)}, ensure_ascii=False, indent=2))
        return
    if args.validate_only:
        manifest = load_manifest() if MANIFEST_PATH.exists() else None
        print(json.dumps({"validation": validation, "manifest_tasks": manifest["task_count"] if manifest else None}, ensure_ascii=False, indent=2))
        return
    if args.probe_only:
        print(json.dumps(probe_key_pool(args.key_pool), ensure_ascii=False, indent=2))
        return

    ensure_clean_worktree()
    manifest = load_manifest()
    run_root = (args.run_root or ROOT / "runs" / "scientific" / "finance_event_chain_full" / current_commit() / "full2024").resolve()
    config = initialize_run(manifest, run_root)
    keys = load_siliconflow_keys(args.key_pool)
    router = ConcurrentSiliconFlowKeyRouter(
        keys,
        probe=direct_key_probe,
        max_concurrency=config.max_concurrency,
    )
    client = AuditedJsonClient(router=router, run_root=run_root, config=config)
    news = read_news()
    target_prices, all_prices = read_prices()
    tasks = manifest["tasks"]

    if args.stage in {"all", "extract"}:
        run_extraction_stage(tasks, news, run_root, client)
    if args.stage in {"all", "link"}:
        run_link_stage(tasks, run_root, client)
    if args.stage in {"all", "predict"}:
        run_prediction_stage(tasks, run_root, client, target_prices, all_prices)
    if args.stage in {"all", "report"}:
        rows = evaluate_predictions(tasks, run_root, target_prices, all_prices)
        report = make_report(manifest, run_root, rows)
        atomic_text(run_root / "report.md", report)
        atomic_text(REPORT_PATH, report)
        complete_predictions = len(rows) == len(tasks) * len(STOCKS) * len(METHODS)
        update_progress(
            run_root,
            stage="complete" if complete_predictions else "partial",
            completed=len(rows),
            total=len(tasks) * len(STOCKS) * len(METHODS),
            status="complete" if complete_predictions else "partial",
        )
    print(json.dumps({"run_root": str(run_root), "provider_requests": client.request_count, "status": json.loads((run_root / "progress.json").read_text(encoding="utf-8"))}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
