from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import statistics
import subprocess
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import date, datetime, time as clock_time, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import openpyxl
from jsonschema import Draft202012Validator, FormatChecker
from openai import APIConnectionError, APIStatusError, OpenAI

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experience_control.core.finance_pilot import (
    MemoryStateAssessment,
    MemoryUpdateDecision,
    OutcomeObservation,
    ReflectionMemory,
    TaskContext,
)
from experience_control.selection.token_counter import fixed_token_count
from llm.siliconflow_key_router import (
    DEFAULT_BASE_URL,
    ConcurrentSiliconFlowKeyRouter,
    NoAvailableSiliconFlowKey,
)


SCHEMA_ROOT = ROOT / "schemas" / "finance_memory_state_pilot"
PROMPT_ROOT = ROOT / "prompts" / "finance_memory_state_pilot"
DATA_ROOT = ROOT / "data" / "finance_memory_state_pilot"
MANIFEST_PATH = ROOT / "manifests" / "finance_memory_state_pilot_12.json"
FINAL_REPORT_PATH = ROOT / "reports" / "Finance_金融记忆状态可识别性_先导12题.md"
PROTOCOL_VERSION = "finance-memory-state-pilot-v1"
MODEL_ID = "deepseek-ai/DeepSeek-V4-Flash"
TEMPERATURE = 0.1
SEED = 66
CHAT_HARD_LIMIT = 120
CHAT_NORMAL_LIMIT = 96
INPUT_CNY_PER_MILLION = 0.50
OUTPUT_CNY_PER_MILLION = 1.00
MAX_SELECTED = 4
MAX_MEMORY_TOKENS = 2048
MAX_CANDIDATES = 12
MAX_PARSE_RETRIES = 2
TZ8 = timezone(timedelta(hours=8))
METHODS = (
    "no_memory",
    "unfiltered_top4",
    "fixed_time_decay",
    "global_historical_utility",
    "state_conditioned",
)
STOCKS = {
    "贵州茅台": {
        "code": "600519",
        "collection": "mem_600519_rolling_v7_agentic_qwen_4b",
    },
    "中国铝业": {
        "code": "601600",
        "collection": "mem_601600_rolling_v7_agentic_qwen_4b",
    },
}


class ChatLimitReached(RuntimeError):
    pass


class PilotProtocolError(RuntimeError):
    pass


@dataclass(frozen=True)
class PilotConfig:
    protocol_version: str = PROTOCOL_VERSION
    model_id: str = MODEL_ID
    temperature: float = TEMPERATURE
    seed: int = SEED
    candidate_k: int = MAX_CANDIDATES
    selected_k: int = MAX_SELECTED
    memory_token_budget: int = MAX_MEMORY_TOKENS
    max_parse_retries: int = MAX_PARSE_RETRIES
    chat_normal_limit: int = CHAT_NORMAL_LIMIT
    chat_hard_limit: int = CHAT_HARD_LIMIT
    max_concurrency: int = 4
    structured_output_max_tokens: int = 1600
    prior_provider_requests: int = 0
    reader_prompt_version: str = "finance-fixed-reader-v1"
    selector_prompt_version: str = "finance-state-selector-v1"
    update_prompt_version: str = "finance-memory-update-v1"
    cache_policy: str = "model+temperature+schema+messages content hash"


@dataclass(frozen=True)
class ModelCallResult:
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


_JSONL_LOCK = threading.Lock()


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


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
    temporary.write_text(value, encoding="utf-8", newline="\n")
    os.replace(temporary, path)


def atomic_json(path: Path, value: Any) -> None:
    atomic_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def write_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> None:
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    atomic_text(path, text)


def append_jsonl(path: Path, row: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with _JSONL_LOCK:
        with path.open("a", encoding="utf-8", newline="\n") as output:
            output.write(json.dumps(row, ensure_ascii=False) + "\n")
            output.flush()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def git_commit(repo: Path) -> str:
    return subprocess.check_output(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True
    ).strip()


def git_status(repo: Path) -> str:
    return subprocess.check_output(
        ["git", "-C", str(repo), "status", "--porcelain"], text=True
    )


def git_branch(repo: Path) -> str:
    return subprocess.check_output(
        ["git", "-C", str(repo), "branch", "--show-current"], text=True
    ).strip()


def schema(name: str) -> dict[str, Any]:
    return json.loads((SCHEMA_ROOT / f"{name}.schema.json").read_text(encoding="utf-8"))


def validate(name: str, value: Mapping[str, Any]) -> None:
    validator = Draft202012Validator(schema(name), format_checker=FormatChecker())
    errors = sorted(validator.iter_errors(value), key=lambda item: list(item.path))
    if errors:
        first = errors[0]
        location = ".".join(str(part) for part in first.path) or "<root>"
        raise PilotProtocolError(f"{name} schema violation at {location}: {first.message}")


def workbook_rows(path: Path) -> list[dict[str, Any]]:
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    rows = workbook.active.iter_rows(values_only=True)
    headers = [str(value) for value in next(rows)]
    return [dict(zip(headers, row)) for row in rows if any(value is not None for value in row)]


def csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def parse_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()


def iso_at(day: date, hour: int, minute: int) -> str:
    return datetime.combine(day, clock_time(hour, minute), tzinfo=TZ8).isoformat()


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def build_lagged_market_states(price_rows: Sequence[Mapping[str, str]]) -> dict[str, dict[str, Any]]:
    rows = sorted(price_rows, key=lambda row: row["日期"])
    closes = [float(row["收盘"]) for row in rows]
    volumes = [float(row["成交量"]) for row in rows]
    returns = [0.0]
    for index in range(1, len(rows)):
        returns.append((closes[index] / closes[index - 1] - 1.0) * 100.0)
    states: dict[str, dict[str, Any]] = {}
    for task_index in range(1, len(rows)):
        index = task_index - 1
        close = closes[index]
        ma20 = mean(closes[max(0, index - 19) : index + 1])
        ma60 = mean(closes[max(0, index - 59) : index + 1])
        if index < 59:
            trend = "震荡横盘"
        elif close > ma20 > ma60:
            trend = "上涨趋势"
        elif close < ma20 < ma60:
            trend = "下跌趋势"
        else:
            trend = "震荡横盘"
        recent_returns = returns[max(1, index - 19) : index + 1]
        volatility_value = statistics.stdev(recent_returns) if len(recent_returns) > 1 else 0.0
        if volatility_value > 2.5:
            volatility = "高波动"
        elif volatility_value < 1.0:
            volatility = "低波动"
        else:
            volatility = "正常波动"
        volume_average = mean(volumes[max(0, index - 9) : index + 1])
        relative_volume = volumes[index] / volume_average if volume_average else 1.0
        if relative_volume > 1.8:
            volume = "放量异常"
        elif relative_volume < 0.6:
            volume = "缩量"
        else:
            volume = "量能正常"
        return_5d = (
            (close / closes[index - 5] - 1.0) * 100.0 if index >= 5 else 0.0
        )
        task_day = rows[task_index]["日期"]
        states[task_day] = {
            "as_of": rows[index]["日期"],
            "trend": trend,
            "volatility": volatility,
            "volume": volume,
            "technical_anchor": "多头排列" if close > ma20 else "空头排列",
            "return_5d_pct": round(return_5d, 4),
        }
    return states


def normalize_clusters(raw: Any, task_id: str) -> tuple[tuple[str, ...], tuple[dict[str, str], ...]]:
    try:
        records = json.loads(str(raw))
    except (TypeError, ValueError, json.JSONDecodeError) as error:
        raise PilotProtocolError(f"could not parse clusters for {task_id}") from error
    ranked = sorted(
        records,
        key=lambda item: (-float(item.get("impact_score", 0) or 0), str(item.get("topic", ""))),
    )[:8]
    output: list[dict[str, str]] = []
    for index, item in enumerate(ranked, start=1):
        information_id = "INFO-" + sha256_text(
            f"{task_id}:{index}:{item.get('spo_summary', '')}"
        )[:12]
        output.append(
            {
                "information_id": information_id,
                "topic": str(item.get("topic", "")),
                "temporal_type": str(item.get("temporal_type", "")),
                "summary": str(item.get("spo_summary", "")),
                "insight": str(item.get("insight", "")),
            }
        )
    return tuple(item["information_id"] for item in output), tuple(output)


def read_collection_memories(db_path: Path, collection_name: str) -> list[dict[str, Any]]:
    connection = sqlite3.connect("file:" + str(db_path) + "?mode=ro", uri=True)
    try:
        rows = connection.execute(
            """
            SELECT e.id, e.embedding_id, em.key,
                   em.string_value, em.int_value, em.float_value, em.bool_value
            FROM collections c
            JOIN segments s ON s.collection = c.id AND s.scope = 'METADATA'
            JOIN embeddings e ON e.segment_id = s.id
            JOIN embedding_metadata em ON em.id = e.id
            WHERE c.name = ? AND e.embedding_id LIKE 'reflection_%'
            ORDER BY e.embedding_id, em.key
            """,
            (collection_name,),
        ).fetchall()
    finally:
        connection.close()
    by_id: dict[str, dict[str, Any]] = {}
    for _, memory_id, key, string_value, int_value, float_value, bool_value in rows:
        record = by_id.setdefault(memory_id, {"memory_id": memory_id})
        value = string_value
        if value is None and int_value is not None:
            value = int_value
        if value is None and float_value is not None:
            value = float_value
        if value is None and bool_value is not None:
            value = bool(bool_value)
        record[key] = value
    return list(by_id.values())


_LATIN = re.compile(r"[A-Za-z0-9_]+")
_CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")


def bm25_tokens(text: str) -> list[str]:
    latin = [item.lower() for item in _LATIN.findall(text)]
    chars = _CJK.findall(text)
    bigrams = [chars[index] + chars[index + 1] for index in range(len(chars) - 1)]
    return latin + chars + bigrams


def bm25_scores(query: str, documents: Sequence[str]) -> list[float]:
    query_terms = bm25_tokens(query)
    tokenized = [bm25_tokens(document) for document in documents]
    average_length = mean([len(items) for items in tokenized]) or 1.0
    document_frequency: Counter[str] = Counter()
    for items in tokenized:
        document_frequency.update(set(items))
    total_documents = len(tokenized)
    scores: list[float] = []
    for items in tokenized:
        frequencies = Counter(items)
        score = 0.0
        for term in query_terms:
            frequency = frequencies.get(term, 0)
            if not frequency:
                continue
            df = document_frequency.get(term, 0)
            inverse = math.log(1.0 + (total_documents - df + 0.5) / (df + 0.5))
            denominator = frequency + 1.5 * (1.0 - 0.75 + 0.75 * len(items) / average_length)
            score += inverse * frequency * 2.5 / denominator
        scores.append(score)
    return scores


def task_query(task_context: Mapping[str, Any]) -> str:
    state = task_context["market_state"]
    information = " ".join(
        f"{item['topic']} {item['temporal_type']} {item['summary']} {item['insight']}"
        for item in task_context["visible_information"]
    )
    return (
        f"{task_context['target_entity']} {task_context['task_goal']} "
        f"{state['trend']} {state['volatility']} {state['volume']} "
        f"{state['technical_anchor']} {information}"
    )


def historical_weight(
    memory_id: str, task_day: date, traces: Mapping[str, Sequence[Mapping[str, Any]]]
) -> float:
    weight = 2.0
    for trace in traces.get(memory_id, ()):
        if parse_date(trace["date"]) >= task_day:
            break
        weight = float(trace["new_weight"])
    return round(weight, 6)


def select_balanced_tasks(tasks: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    eligible = [task for task in tasks if len(task["candidate_pool"]["candidates"]) >= 4]
    grouped: dict[tuple[str, str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for task in eligible:
        strata = task["offline_strata"]
        grouped[(strata["stock"], strata["trend"], strata["legacy_change"])].append(task)
    stocks = tuple(STOCKS)
    trends = ("上涨趋势", "震荡横盘", "下跌趋势")
    changes = ("wrong_to_right", "right_to_wrong", "unchanged")
    keys = tuple((stock, trend, change) for stock in stocks for trend in trends for change in changes)
    stock_index = {value: index for index, value in enumerate(stocks)}
    trend_index = {value: index for index, value in enumerate(trends)}
    change_index = {value: index for index, value in enumerate(changes)}

    @lru_cache(maxsize=None)
    def search(
        index: int,
        stock_remaining: tuple[int, ...],
        trend_remaining: tuple[int, ...],
        change_remaining: tuple[int, ...],
    ) -> tuple[int, ...] | None:
        if index == len(keys):
            if not any(stock_remaining + trend_remaining + change_remaining):
                return ()
            return None
        stock, trend, change = keys[index]
        si, ti, ci = stock_index[stock], trend_index[trend], change_index[change]
        maximum = min(
            len(grouped.get((stock, trend, change), ())),
            stock_remaining[si],
            trend_remaining[ti],
            change_remaining[ci],
        )
        for count in range(maximum, -1, -1):
            new_stock = list(stock_remaining)
            new_trend = list(trend_remaining)
            new_change = list(change_remaining)
            new_stock[si] -= count
            new_trend[ti] -= count
            new_change[ci] -= count
            suffix = search(index + 1, tuple(new_stock), tuple(new_trend), tuple(new_change))
            if suffix is not None:
                return (count,) + suffix
        return None

    counts = search(0, (6, 6), (4, 4, 4), (4, 4, 4))
    if counts is None:
        raise PilotProtocolError(
            "could not construct an exact 6/6 stock, 4/4/4 trend, 4/4/4 legacy-change pilot"
        )
    selected: list[dict[str, Any]] = []
    for key, count in zip(keys, counts):
        ordered = sorted(
            grouped.get(key, ()),
            key=lambda task: sha256_text(f"{SEED}:{task['task_id']}"),
        )
        selected.extend(dict(task) for task in ordered[:count])
    selected.sort(key=lambda task: sha256_text(f"manifest:{SEED}:{task['task_id']}"))
    if len(selected) != 12:
        raise PilotProtocolError(f"expected 12 selected tasks, got {len(selected)}")
    for index, task in enumerate(selected):
        task["intervention_type"] = "delete_target" if index % 2 == 0 else "inject_mismatch"
    return selected


def prepare_data(source_root: Path, manifest_path: Path) -> dict[str, Any]:
    source_root = source_root.resolve()
    output_dir = DATA_ROOT
    output_dir.mkdir(parents=True, exist_ok=True)
    source_files: list[Path] = []
    task_records: list[dict[str, Any]] = []
    task_by_stock_date: dict[tuple[str, date], dict[str, Any]] = {}
    traces_by_memory: dict[str, list[dict[str, Any]]] = defaultdict(list)
    source_outcomes: dict[str, dict[str, Any]] = {}

    for stock, stock_info in STOCKS.items():
        workbook_path = source_root / "output" / f"{stock}_rolling_log_v7.xlsx"
        price_path = source_root / "source" / f"{stock}_{stock_info['code']}_2024_hfq.csv"
        trace_path = source_root / "output" / f"{stock}_weight_trace.csv"
        source_files.extend((workbook_path, price_path, trace_path))
        lagged_states = build_lagged_market_states(csv_rows(price_path))
        for row_index, row in enumerate(workbook_rows(workbook_path), start=2):
            task_day = parse_date(row["date"])
            day_text = task_day.isoformat()
            if day_text not in lagged_states:
                continue
            task_id = f"FIN-{stock_info['code']}-{day_text}"
            visible_ids, visible_information = normalize_clusters(row["clusters"], task_id)
            context = TaskContext(
                task_id=task_id,
                target_entity=f"{stock}（{stock_info['code']}）",
                decision_time=iso_at(task_day, 9, 0),
                forecast_horizon="当日收盘相对前一交易日收盘的方向",
                task_goal="根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
                market_state=lagged_states[day_text],
                visible_information_ids=visible_ids,
                visible_information=visible_information,
            ).to_dict()
            validate("task_context", context)
            ground_truth = "涨" if "涨" in str(row["ground_truth"]) else "跌"
            draft_prediction = "涨" if "涨" in str(row["draft_prediction"]) else "跌"
            final_prediction = "涨" if "涨" in str(row["final_prediction"]) else "跌"
            outcome = OutcomeObservation(
                outcome_id=f"OUT-{stock_info['code']}-{day_text}",
                task_id=task_id,
                observed_at=iso_at(task_day, 15, 30),
                matured=True,
                outcome_label=ground_truth,
                task_score={
                    "reference_prediction": final_prediction,
                    "correct": final_prediction == ground_truth,
                    "pct_change": float(row["pct_chg"]),
                },
                source_ref=f"{workbook_path.name}#row={row_index}",
            ).to_dict()
            validate("outcome_observation", outcome)
            if draft_prediction != ground_truth and final_prediction == ground_truth:
                legacy_change = "wrong_to_right"
            elif draft_prediction == ground_truth and final_prediction != ground_truth:
                legacy_change = "right_to_wrong"
            else:
                legacy_change = "unchanged"
            record = {
                "task_id": task_id,
                "task_context": context,
                "outcome_observation": outcome,
                "offline_strata": {
                    "stock": stock,
                    "trend": context["market_state"]["trend"],
                    "legacy_change": legacy_change,
                },
                "offline_legacy": {
                    "draft_prediction": draft_prediction,
                    "final_prediction": final_prediction,
                },
            }
            task_records.append(record)
            task_by_stock_date[(stock, task_day)] = record
            source_outcomes[task_id] = outcome
        for trace in csv_rows(trace_path):
            trace_value: dict[str, Any] = dict(trace)
            for key in ("old_weight", "delta", "new_weight"):
                trace_value[key] = float(trace_value[key])
            traces_by_memory[trace_value["memory_id"]].append(trace_value)

    for records in traces_by_memory.values():
        records.sort(key=lambda row: (row["date"], row["memory_id"]))

    db_path = source_root / "chroma_db" / "chroma.sqlite3"
    source_files.append(db_path)
    memory_registry: list[dict[str, Any]] = []
    link_registry: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    memory_by_stock: dict[str, list[dict[str, Any]]] = defaultdict(list)
    reconciliation: list[dict[str, Any]] = []
    for stock, stock_info in STOCKS.items():
        for raw in read_collection_memories(db_path, stock_info["collection"]):
            memory_day = parse_date(raw.get("date", ""))
            source_task = task_by_stock_date.get((stock, memory_day))
            if source_task is None:
                unresolved.append(
                    {"stock": stock, "memory_id": raw["memory_id"], "reason": "no unique source task for memory date"}
                )
                continue
            content = str(raw.get("chroma:document", "")).strip()
            applicability = "; ".join(
                item
                for item in (
                    f"市场状态={raw.get('regime')}" if raw.get("regime") else "",
                    f"趋势={raw.get('trend')}" if raw.get("trend") else "",
                    f"来源预测={raw.get('prediction_snapshot')}" if raw.get("prediction_snapshot") else "",
                )
                if item
            )
            outcome = source_outcomes[source_task["task_id"]]
            memory = ReflectionMemory(
                memory_id=str(raw["memory_id"]),
                content=content,
                derived_from=(source_task["task_id"], outcome["outcome_id"]),
                applicability_condition=applicability,
                created_at=iso_at(memory_day, 15, 30),
                version_id="MV-" + sha256_text(f"{raw['memory_id']}:{content}")[:16],
            ).to_dict()
            validate("reflection_memory", memory)
            registry_row = {
                "stock": stock,
                "collection": stock_info["collection"],
                "memory": memory,
                "snapshot_metadata": {
                    key: value
                    for key, value in raw.items()
                    if key not in {"chroma:document"}
                },
                "content_hash": sha256_text(content),
            }
            link_row = {
                "stock": stock,
                "memory_id": memory["memory_id"],
                "source_task_id": source_task["task_id"],
                "outcome": outcome,
            }
            memory_registry.append(registry_row)
            link_registry.append(link_row)
            memory_by_stock[stock].append({"memory": memory, "outcome": outcome, "snapshot": raw})
            replay_final = historical_weight(memory["memory_id"], date.max, traces_by_memory)
            snapshot_final = float(raw.get("importance", 2.0))
            reconciliation.append(
                {
                    "stock": stock,
                    "memory_id": memory["memory_id"],
                    "replayed_final_weight": replay_final,
                    "snapshot_final_weight": snapshot_final,
                    "difference": round(snapshot_final - replay_final, 6),
                    "status": "matched" if abs(snapshot_final - replay_final) < 1e-6 else "snapshot_contains_unlogged_or_nontrace_updates",
                }
            )

    candidates_by_task: list[dict[str, Any]] = []
    for task in task_records:
        stock = task["offline_strata"]["stock"]
        task_day = parse_date(task["task_context"]["decision_time"])
        eligible = [
            item
            for item in memory_by_stock[stock]
            if datetime.fromisoformat(item["memory"]["created_at"])
            < datetime.fromisoformat(task["task_context"]["decision_time"])
            and datetime.fromisoformat(item["outcome"]["observed_at"])
            <= datetime.fromisoformat(task["task_context"]["decision_time"])
        ]
        query = task_query(task["task_context"])
        scores = bm25_scores(query, [item["memory"]["content"] for item in eligible])
        ranked = sorted(
            zip(eligible, scores),
            key=lambda pair: (-pair[1], pair[0]["memory"]["memory_id"]),
        )[:MAX_CANDIDATES]
        candidates: list[dict[str, Any]] = []
        for rank, (item, score) in enumerate(ranked, start=1):
            created_day = parse_date(item["memory"]["created_at"])
            candidates.append(
                {
                    "rank": rank,
                    "bm25_score": round(float(score), 8),
                    "age_days": (task_day - created_day).days,
                    "historical_weight": historical_weight(
                        item["memory"]["memory_id"], task_day, traces_by_memory
                    ),
                    "memory": item["memory"],
                    "historical_outcome": item["outcome"],
                }
            )
        pool = {
            "task_id": task["task_id"],
            "retrieval_policy": "local-bm25-finance-point-in-time-v1",
            "query_hash": sha256_text(query),
            "candidates": candidates,
        }
        pool["candidate_pool_hash"] = sha256_text(canonical_json(pool))
        task["candidate_pool"] = pool
        candidates_by_task.append(pool)

    selected = select_balanced_tasks(task_records)
    snapshot_files = []
    for path in source_files:
        snapshot_files.append(
            {
                "path": str(path),
                "size": path.stat().st_size,
                "sha256": sha256_file(path),
            }
        )
    source_snapshot = {
        "source_root": str(source_root),
        "source_git_commit": git_commit(source_root),
        "source_git_dirty": bool(git_status(source_root).strip()),
        "files": snapshot_files,
        "collections": {stock: value["collection"] for stock, value in STOCKS.items()},
        "created_at": datetime.now(TZ8).isoformat(),
    }
    schema_hashes = {
        path.name: sha256_file(path) for path in sorted(SCHEMA_ROOT.glob("*.json"))
    }
    prompt_hashes = {
        path.name: sha256_file(path) for path in sorted(PROMPT_ROOT.glob("*.md"))
    }
    manifest = {
        "protocol_version": PROTOCOL_VERSION,
        "selection_seed": SEED,
        "source_snapshot_hash": sha256_text(canonical_json(source_snapshot)),
        "schema_hashes": schema_hashes,
        "prompt_hashes": prompt_hashes,
        "online_field_policy": {
            "task_context": "task_context schema fields only",
            "candidate": "memory plus source historical outcome matured before decision_time",
            "excluded": [
                "current outcome",
                "pct_change",
                "legacy draft/final predictions",
                "legacy change stratum",
                "intervention result",
            ],
        },
        "tasks": selected,
    }
    source_snapshot["snapshot_hash"] = manifest["source_snapshot_hash"]
    atomic_json(output_dir / "source_snapshot.json", source_snapshot)
    write_jsonl(output_dir / "task_registry.jsonl", task_records)
    write_jsonl(output_dir / "memory_registry.jsonl", memory_registry)
    write_jsonl(output_dir / "memory_outcome_links.jsonl", link_registry)
    write_jsonl(
        output_dir / "historical_weight_timeline.jsonl",
        [row for values in traces_by_memory.values() for row in values],
    )
    write_jsonl(output_dir / "unresolved_memory_links.jsonl", unresolved)
    write_jsonl(output_dir / "historical_weight_reconciliation.jsonl", reconciliation)
    write_jsonl(output_dir / "candidate_pools.jsonl", candidates_by_task)
    atomic_json(manifest_path, manifest)
    return manifest


def trim_text_to_tokens(text: str, budget: int) -> str:
    if fixed_token_count(text) <= budget:
        return text
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if fixed_token_count(text[:middle]) <= max(0, budget - 1):
            low = middle
        else:
            high = middle - 1
    return text[:low] + "…"


def final_memory_set(
    candidates_by_id: Mapping[str, Mapping[str, Any]], selected_ids: Sequence[str]
) -> dict[str, Any]:
    selected = [candidates_by_id[memory_id] for memory_id in selected_ids if memory_id in candidates_by_id]
    remaining = MAX_MEMORY_TOKENS
    rendered: list[dict[str, Any]] = []
    for index, candidate in enumerate(selected):
        members_left = len(selected) - index
        allowance = max(1, remaining // members_left)
        memory = candidate["memory"]
        historical = candidate["historical_outcome"]
        content = trim_text_to_tokens(memory["content"], allowance)
        used = fixed_token_count(content)
        remaining -= used
        rendered.append(
            {
                "memory_id": memory["memory_id"],
                "created_at": memory["created_at"],
                "applicability_condition": memory["applicability_condition"],
                "content": content,
                "historical_outcome": {
                    "outcome_id": historical["outcome_id"],
                    "outcome_label": historical["outcome_label"],
                    "reference_prediction": historical["task_score"]["reference_prediction"],
                    "reference_correct": historical["task_score"]["correct"],
                    "observed_at": historical["observed_at"],
                },
                "fixed_tokens": used,
            }
        )
    return {
        "memory_ids": [item["memory_id"] for item in rendered],
        "memories": rendered,
        "fixed_tokens": sum(item["fixed_tokens"] for item in rendered),
    }


def prompt_messages(template_name: str, payload: Mapping[str, Any], schema_name: str) -> list[dict[str, str]]:
    system = (PROMPT_ROOT / template_name).read_text(encoding="utf-8").strip()
    user = (
        "输出JSON Schema：\n"
        + json.dumps(schema(schema_name), ensure_ascii=False, indent=2)
        + "\n\n本次输入：\n"
        + json.dumps(payload, ensure_ascii=False, indent=2)
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def rendered_prompt(messages: Sequence[Mapping[str, str]]) -> str:
    return "\n\n".join(f"## {item['role']}\n\n{item['content']}" for item in messages) + "\n"


class JsonCallManager:
    def __init__(
        self,
        *,
        router: ConcurrentSiliconFlowKeyRouter,
        output_root: Path,
        config: PilotConfig,
    ) -> None:
        self.router = router
        self.output_root = output_root
        self.config = config
        self.usage_path = output_root / "usage.jsonl"
        self.cache_path = output_root / "cache" / "model_responses.jsonl"
        self._lock = threading.Lock()
        self._budget = self.config.prior_provider_requests + sum(
            int(row.get("request_count", 0)) for row in read_jsonl(self.usage_path)
        )
        self._cache = {
            row["input_hash"]: row for row in read_jsonl(self.cache_path) if row.get("status") == "succeeded"
        }
        self._inflight: dict[str, threading.Event] = {}
        self._clients: dict[str, OpenAI] = {}

    @property
    def provider_requests(self) -> int:
        with self._lock:
            return self._budget

    def _reserve(self) -> int:
        with self._lock:
            if self._budget >= self.config.chat_hard_limit:
                raise ChatLimitReached(
                    f"chat hard limit reached: {self._budget}/{self.config.chat_hard_limit}"
                )
            self._budget += 1
            return self._budget

    def _client(self, fingerprint: str, api_key: str) -> OpenAI:
        with self._lock:
            client = self._clients.get(fingerprint)
            if client is None:
                client = OpenAI(
                    api_key=api_key,
                    base_url=DEFAULT_BASE_URL,
                    timeout=120.0,
                    max_retries=0,
                )
                self._clients[fingerprint] = client
            return client

    def _record_usage(self, record: Mapping[str, Any]) -> None:
        append_jsonl(self.usage_path, record)

    def call(
        self,
        *,
        task_id: str,
        role: str,
        method: str | None,
        messages: Sequence[Mapping[str, str]],
        schema_name: str,
    ) -> ModelCallResult:
        request_identity = {
            "model": self.config.model_id,
            "temperature": self.config.temperature,
            "schema": schema_name,
            "messages": list(messages),
        }
        input_hash = sha256_text(canonical_json(request_identity))
        with self._lock:
            cached = self._cache.get(input_hash)
            if cached is not None:
                self._record_usage(
                    {
                        "task_id": task_id,
                        "role": role,
                        "method": method,
                        "input_hash": input_hash,
                        "request_count": 0,
                        "cached": True,
                        "status": "succeeded",
                    }
                )
                return ModelCallResult(
                    parsed=cached["parsed"],
                    raw_response=cached["raw_response"],
                    input_hash=input_hash,
                    output_hash=cached["output_hash"],
                    cached=True,
                    request_count=0,
                    prompt_tokens=None,
                    completion_tokens=None,
                    latency_seconds=0.0,
                    cost_cny=0.0,
                )
            event = self._inflight.get(input_hash)
            if event is None:
                event = threading.Event()
                self._inflight[input_hash] = event
                producer = True
            else:
                producer = False
        if not producer:
            event.wait(timeout=300.0)
            with self._lock:
                cached = self._cache.get(input_hash)
            if cached is None:
                raise PilotProtocolError(f"deduplicated model call failed for {input_hash}")
            self._record_usage(
                {
                    "task_id": task_id,
                    "role": role,
                    "method": method,
                    "input_hash": input_hash,
                    "request_count": 0,
                    "cached": True,
                    "status": "succeeded",
                }
            )
            return ModelCallResult(
                parsed=cached["parsed"],
                raw_response=cached["raw_response"],
                input_hash=input_hash,
                output_hash=cached["output_hash"],
                cached=True,
                request_count=0,
                prompt_tokens=None,
                completion_tokens=None,
                latency_seconds=0.0,
                cost_cny=0.0,
            )
        try:
            last_error: BaseException | None = None
            for attempt in range(self.config.max_parse_retries + 1):
                started = time.perf_counter()
                lease = None
                try:
                    with self.router.lease() as lease:
                        request_number = self._reserve()
                        response = self._client(lease.fingerprint, lease.api_key).chat.completions.create(
                            model=self.config.model_id,
                            messages=list(messages),
                            temperature=self.config.temperature,
                            seed=self.config.seed,
                            max_tokens=(
                                self.config.structured_output_max_tokens
                                if role in {"state_selector", "update_decision"}
                                else 800
                            ),
                            response_format={"type": "json_object"},
                            extra_body={"enable_thinking": False},
                        )
                    latency = time.perf_counter() - started
                    raw = response.choices[0].message.content or ""
                    parsed = json.loads(raw)
                    validate(schema_name, parsed)
                    usage = response.usage
                    prompt_tokens = getattr(usage, "prompt_tokens", None)
                    completion_tokens = getattr(usage, "completion_tokens", None)
                    cost_cny = None
                    if prompt_tokens is not None and completion_tokens is not None:
                        cost_cny = (
                            prompt_tokens * INPUT_CNY_PER_MILLION
                            + completion_tokens * OUTPUT_CNY_PER_MILLION
                        ) / 1_000_000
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
                        "cost_cny": cost_cny,
                    }
                    self._record_usage(record)
                    cache_record = {
                        "input_hash": input_hash,
                        "output_hash": output_hash,
                        "raw_response": raw,
                        "parsed": parsed,
                        "status": "succeeded",
                    }
                    append_jsonl(self.cache_path, cache_record)
                    with self._lock:
                        self._cache[input_hash] = cache_record
                    return ModelCallResult(
                        parsed=parsed,
                        raw_response=raw,
                        input_hash=input_hash,
                        output_hash=output_hash,
                        cached=False,
                        request_count=1,
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                        latency_seconds=latency,
                        cost_cny=cost_cny,
                    )
                except APIStatusError as error:
                    latency = time.perf_counter() - started
                    status_code = getattr(error, "status_code", None)
                    if lease is not None and status_code == 402:
                        self.router.mark_balance_exhausted(lease)
                    if lease is not None and status_code == 429:
                        self.router.mark_rate_limited(lease)
                    self._record_usage(
                        {
                            "task_id": task_id,
                            "role": role,
                            "method": method,
                            "attempt": attempt + 1,
                            "input_hash": input_hash,
                            "request_count": 1,
                            "cached": False,
                            "status": "failed",
                            "status_code": status_code,
                            "error_type": type(error).__name__,
                            "key_fingerprint": lease.fingerprint if lease else None,
                            "latency_seconds": round(latency, 6),
                        }
                    )
                    last_error = error
                    if status_code not in {402, 429, 500, 502, 503, 504}:
                        break
                except APIConnectionError as error:
                    latency = time.perf_counter() - started
                    self._record_usage(
                        {
                            "task_id": task_id,
                            "role": role,
                            "method": method,
                            "attempt": attempt + 1,
                            "input_hash": input_hash,
                            "request_count": 1,
                            "cached": False,
                            "status": "failed",
                            "error_type": type(error).__name__,
                            "key_fingerprint": lease.fingerprint if lease else None,
                            "latency_seconds": round(latency, 6),
                        }
                    )
                    last_error = error
                except (json.JSONDecodeError, PilotProtocolError) as error:
                    latency = time.perf_counter() - started
                    self._record_usage(
                        {
                            "task_id": task_id,
                            "role": role,
                            "method": method,
                            "attempt": attempt + 1,
                            "input_hash": input_hash,
                            "request_count": 1,
                            "cached": False,
                            "status": "failed",
                            "error_type": type(error).__name__,
                            "key_fingerprint": lease.fingerprint if lease else None,
                            "latency_seconds": round(latency, 6),
                        }
                    )
                    last_error = error
                if attempt < self.config.max_parse_retries:
                    time.sleep(min(2.0 ** attempt, 4.0))
            raise PilotProtocolError(
                f"model call failed after {self.config.max_parse_retries + 1} attempts: {type(last_error).__name__}"
            ) from last_error
        finally:
            with self._lock:
                waiting = self._inflight.pop(input_hash, None)
                if waiting is not None:
                    waiting.set()


def leak_check(task: Mapping[str, Any]) -> None:
    forbidden = {"ground_truth", "pct_chg", "draft_prediction", "final_prediction", "legacy_change", "intervention_result"}

    def visit(value: Any) -> None:
        if isinstance(value, Mapping):
            for key, item in value.items():
                if str(key) in forbidden:
                    raise PilotProtocolError(f"online payload contains forbidden field: {key}")
                visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)

    visit(task)


def selection_payload(task: Mapping[str, Any]) -> dict[str, Any]:
    context = task["task_context"]
    compact_context = {
        "task_id": context["task_id"],
        "target_entity": context["target_entity"],
        "decision_time": context["decision_time"],
        "forecast_horizon": context["forecast_horizon"],
        "task_goal": context["task_goal"],
        "market_state": context["market_state"],
        "visible_information": [
            {
                "information_id": item["information_id"],
                "topic": item["topic"],
                "temporal_type": item["temporal_type"],
                "summary": item["summary"],
            }
            for item in context["visible_information"]
        ],
    }
    candidates = []
    for candidate in task["candidate_pool"]["candidates"]:
        memory = dict(candidate["memory"])
        memory["content"] = trim_text_to_tokens(memory["content"], 300)
        historical = candidate["historical_outcome"]
        candidates.append(
            {
                "memory": memory,
                "historical_outcome": {
                    "outcome_id": historical["outcome_id"],
                    "observed_at": historical["observed_at"],
                    "outcome_label": historical["outcome_label"],
                    "reference_prediction": historical["task_score"]["reference_prediction"],
                    "reference_correct": historical["task_score"]["correct"],
                },
            }
        )
    payload = {
        "task_context": compact_context,
        "candidate_memories": candidates,
        "budget": {"max_memories": MAX_SELECTED, "max_memory_tokens": MAX_MEMORY_TOKENS},
    }
    leak_check(payload)
    return payload


def reader_payload(task_context: Mapping[str, Any], memory_set: Mapping[str, Any]) -> dict[str, Any]:
    payload = {"task_context": task_context, "final_memory_set": memory_set["memories"]}
    leak_check(payload)
    return payload


def call_and_save(
    manager: JsonCallManager,
    *,
    task_id: str,
    role: str,
    method: str | None,
    messages: Sequence[Mapping[str, str]],
    schema_name: str,
    directory: Path,
    stem: str,
) -> ModelCallResult:
    atomic_text(directory / f"{stem}_prompt.md", rendered_prompt(messages))
    result = manager.call(
        task_id=task_id,
        role=role,
        method=method,
        messages=messages,
        schema_name=schema_name,
    )
    atomic_text(directory / f"{stem}_response.md", result.raw_response + "\n")
    atomic_json(
        directory / f"{stem}_result.json",
        {
            "parsed": result.parsed,
            "input_hash": result.input_hash,
            "output_hash": result.output_hash,
            "cached": result.cached,
            "request_count": result.request_count,
            "prompt_tokens": result.prompt_tokens,
            "completion_tokens": result.completion_tokens,
            "latency_seconds": result.latency_seconds,
            "cost_cny": result.cost_cny,
        },
    )
    return result


def baseline_sets(task: Mapping[str, Any]) -> dict[str, list[str]]:
    candidates = task["candidate_pool"]["candidates"]
    return {
        "no_memory": [],
        "unfiltered_top4": [item["memory"]["memory_id"] for item in candidates[:4]],
        "fixed_time_decay": [
            item["memory"]["memory_id"]
            for item in sorted(candidates, key=lambda value: (value["age_days"], value["rank"]))[:4]
        ],
        "global_historical_utility": [
            item["memory"]["memory_id"]
            for item in sorted(candidates, key=lambda value: (-value["historical_weight"], value["rank"]))[:4]
        ],
    }


def validate_state_result(task: Mapping[str, Any], parsed: Mapping[str, Any]) -> MemoryStateAssessment:
    if parsed["task_id"] != task["task_id"]:
        raise PilotProtocolError("state result task_id mismatch")
    candidate_ids = {item["memory"]["memory_id"] for item in task["candidate_pool"]["candidates"]}
    assessment_ids = [item["memory_id"] for item in parsed["assessments"]]
    if len(assessment_ids) != len(set(assessment_ids)) or not set(assessment_ids).issubset(candidate_ids):
        raise PilotProtocolError("state result contains duplicate or unknown assessed memory_id")
    if not set(parsed["selected_memory_ids"]).issubset(candidate_ids):
        raise PilotProtocolError("state result selected an unknown memory_id")
    if not set(parsed["selected_memory_ids"]).issubset(set(assessment_ids)):
        raise PilotProtocolError("every selected memory must have an explicit assessment")
    return MemoryStateAssessment(
        task_id=parsed["task_id"],
        assessments=tuple(parsed["assessments"]),
        selected_memory_ids=tuple(parsed["selected_memory_ids"]),
        set_sufficiency=parsed["set_sufficiency"],
        missing_information=tuple(parsed["missing_information"]),
    )


def validate_update_result(
    task: Mapping[str, Any], selected_ids: Sequence[str], parsed: Mapping[str, Any]
) -> MemoryUpdateDecision:
    if parsed["task_id"] != task["task_id"]:
        raise PilotProtocolError("update result task_id mismatch")
    selected = set(selected_ids)
    if not set(parsed["target_memory_ids"]).issubset(selected):
        raise PilotProtocolError("update result targeted a memory outside the used set")
    decision_ids = [item["memory_id"] for item in parsed["decisions"]]
    if set(decision_ids) != set(parsed["target_memory_ids"]):
        raise PilotProtocolError("update decisions and target_memory_ids disagree")
    return MemoryUpdateDecision(
        task_id=parsed["task_id"],
        target_memory_ids=tuple(parsed["target_memory_ids"]),
        decisions=tuple(parsed["decisions"]),
        needs_intervention=bool(parsed["needs_intervention"]),
    )


def task_output_dir(output_root: Path, task_id: str) -> Path:
    return output_root / "tasks" / re.sub(r"[^A-Za-z0-9_.-]+", "_", task_id)


def completed_task_ids(results_path: Path) -> set[str]:
    return {row["task_id"] for row in read_jsonl(results_path) if row.get("status") == "complete"}


def task_result_change(before: bool, after: bool) -> str:
    if not before and after:
        return "beneficial"
    if before and not after:
        return "harmful"
    return "no_effect"


def run_task(
    task: Mapping[str, Any], manager: JsonCallManager, output_root: Path, config: PilotConfig
) -> dict[str, Any]:
    task_id = task["task_id"]
    task_dir = task_output_dir(output_root, task_id)
    atomic_json(task_dir / "status.json", {"task_id": task_id, "status": "running"})
    atomic_json(task_dir / "task_context.json", task["task_context"])
    atomic_json(task_dir / "candidate_pool.json", task["candidate_pool"])
    atomic_json(task_dir / "outcome_observation.json", task["outcome_observation"])
    candidates_by_id = {
        item["memory"]["memory_id"]: item for item in task["candidate_pool"]["candidates"]
    }

    selector_messages = prompt_messages(
        "state_selector.md", selection_payload(task), "memory_state_assessment"
    )
    selector_call = call_and_save(
        manager,
        task_id=task_id,
        role="state_selector",
        method="state_conditioned",
        messages=selector_messages,
        schema_name="memory_state_assessment",
        directory=task_dir,
        stem="state_selector",
    )
    state = validate_state_result(task, selector_call.parsed)
    state_dict = state.to_dict()
    atomic_json(task_dir / "state_assessment.json", state_dict)

    selected_by_method = baseline_sets(task)
    selected_by_method["state_conditioned"] = list(state.selected_memory_ids)
    final_sets = {
        method: final_memory_set(candidates_by_id, memory_ids)
        for method, memory_ids in selected_by_method.items()
    }
    for method, memory_set in final_sets.items():
        method_dir = task_dir / "methods" / method
        atomic_json(method_dir / "final_set.json", memory_set)

    reader_results: dict[str, dict[str, Any]] = {}

    def run_reader(method: str) -> tuple[str, dict[str, Any]]:
        method_dir = task_dir / "methods" / method
        messages = prompt_messages(
            "fixed_reader.md",
            reader_payload(task["task_context"], final_sets[method]),
            "task_prediction",
        )
        call = call_and_save(
            manager,
            task_id=task_id,
            role="reader",
            method=method,
            messages=messages,
            schema_name="task_prediction",
            directory=method_dir,
            stem="reader",
        )
        prediction = dict(call.parsed)
        correct = prediction["prediction"] == task["outcome_observation"]["outcome_label"]
        metrics = {
            "correct": correct,
            "prediction": prediction["prediction"],
            "reference": task["outcome_observation"]["outcome_label"],
            "selected_memory_count": len(final_sets[method]["memory_ids"]),
            "selected_memory_tokens": final_sets[method]["fixed_tokens"],
        }
        atomic_json(method_dir / "metrics.json", metrics)
        return method, {"prediction": prediction, "metrics": metrics, "call": asdict(call)}

    with ThreadPoolExecutor(max_workers=manager.router.max_concurrency) as executor:
        futures = [executor.submit(run_reader, method) for method in METHODS]
        for future in as_completed(futures):
            method, value = future.result()
            reader_results[method] = value

    update_payload = {
        "task_context": task["task_context"],
        "used_memories": final_sets["state_conditioned"]["memories"],
        "task_prediction": reader_results["state_conditioned"]["prediction"],
        "outcome_observation": task["outcome_observation"],
        "state_assessment": state_dict,
    }
    update_messages = prompt_messages(
        "update_decision.md", update_payload, "memory_update_decision"
    )
    update_call = call_and_save(
        manager,
        task_id=task_id,
        role="update_decision",
        method="state_conditioned",
        messages=update_messages,
        schema_name="memory_update_decision",
        directory=task_dir,
        stem="update_decision",
    )
    update = validate_update_result(
        task, final_sets["state_conditioned"]["memory_ids"], update_call.parsed
    )
    update_dict = update.to_dict()
    atomic_json(task_dir / "update_decision.json", update_dict)

    intervention_type = task["intervention_type"]
    original_ids = list(final_sets["state_conditioned"]["memory_ids"])
    intervention_ids = list(original_ids)
    intervention_target = None
    intervention_status = "ready"
    if intervention_type == "delete_target":
        targets = [memory_id for memory_id in update.target_memory_ids if memory_id in intervention_ids]
        if not targets and intervention_ids:
            effective = [
                item["memory_id"]
                for item in state.assessments
                if item["status"] == "effective" and item["memory_id"] in intervention_ids
            ]
            targets = effective[:1] or intervention_ids[:1]
        if targets:
            intervention_target = targets[0]
            intervention_ids.remove(intervention_target)
        else:
            intervention_status = "indeterminate_no_selected_target"
    else:
        excluded = set(candidates_by_id) - set(intervention_ids)
        mismatch = sorted(
            (
                item
                for item in state.assessments
                if item["status"] == "condition_mismatch" and item["memory_id"] in excluded
            ),
            key=lambda item: -float(item["confidence"]),
        )
        if mismatch and len(intervention_ids) < MAX_SELECTED:
            intervention_target = mismatch[0]["memory_id"]
            intervention_ids.append(intervention_target)
        elif not mismatch:
            intervention_status = "indeterminate_no_mismatch_candidate"
        else:
            intervention_status = "indeterminate_set_at_budget"

    intervention: dict[str, Any] = {
        "task_id": task_id,
        "intervention_type": intervention_type,
        "status": intervention_status,
        "target_memory_id": intervention_target,
        "original_memory_ids": original_ids,
        "intervention_memory_ids": intervention_ids,
    }
    if intervention_status == "ready":
        intervention_set = final_memory_set(candidates_by_id, intervention_ids)
        intervention_dir = task_dir / "intervention"
        atomic_json(intervention_dir / "final_set.json", intervention_set)
        messages = prompt_messages(
            "fixed_reader.md",
            reader_payload(task["task_context"], intervention_set),
            "task_prediction",
        )
        intervention_call = call_and_save(
            manager,
            task_id=task_id,
            role="intervention_reader",
            method=intervention_type,
            messages=messages,
            schema_name="task_prediction",
            directory=intervention_dir,
            stem="reader",
        )
        original_correct = reader_results["state_conditioned"]["metrics"]["correct"]
        intervention_correct = (
            intervention_call.parsed["prediction"]
            == task["outcome_observation"]["outcome_label"]
        )
        intervention.update(
            {
                "prediction": intervention_call.parsed,
                "correct": intervention_correct,
                "change": task_result_change(original_correct, intervention_correct),
                "call": asdict(intervention_call),
            }
        )
    atomic_json(task_dir / "intervention.json", intervention)

    result = {
        "task_id": task_id,
        "status": "complete",
        "offline_strata": task["offline_strata"],
        "candidate_pool_hash": task["candidate_pool"]["candidate_pool_hash"],
        "candidate_count": len(task["candidate_pool"]["candidates"]),
        "methods": {
            method: {
                "final_set": final_sets[method],
                "prediction": reader_results[method]["prediction"],
                "metrics": reader_results[method]["metrics"],
                "cached": reader_results[method]["call"]["cached"],
            }
            for method in METHODS
        },
        "state_assessment": state_dict,
        "update_decision": update_dict,
        "intervention": intervention,
        "manual_review_status": "pending",
    }
    atomic_json(task_dir / "result.json", result)
    atomic_json(
        task_dir / "status.json",
        {"task_id": task_id, "status": "complete", "completed_at": datetime.now(TZ8).isoformat()},
    )
    return result


def aggregate_report(
    results: Sequence[Mapping[str, Any]],
    usage: Sequence[Mapping[str, Any]],
    *,
    commit: str,
    prior_provider_requests: int = 0,
) -> str:
    completed = [row for row in results if row.get("status") == "complete"]
    lines = [
        "# 金融记忆状态可识别性先导实验",
        "",
        f"协议：`{PROTOCOL_VERSION}`  ",
        f"代码提交：`{commit}`  ",
        f"完成任务：{len(completed)}/12  ",
        f"模型：`{MODEL_ID}`；温度：{TEMPERATURE}",
        "",
        "## 五种条件",
        "",
        "| 条件 | 样本数 | 正确数 | 准确率 | 平均记忆数 | 平均记忆词元 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for method in METHODS:
        rows = [row["methods"][method] for row in completed if method in row.get("methods", {})]
        correct = sum(bool(row["metrics"]["correct"]) for row in rows)
        accuracy = correct / len(rows) if rows else 0.0
        lines.append(
            f"| {method} | {len(rows)} | {correct} | {accuracy:.2%} | "
            f"{mean([row['metrics']['selected_memory_count'] for row in rows]):.2f} | "
            f"{mean([row['metrics']['selected_memory_tokens'] for row in rows]):.2f} |"
        )
    changes = Counter(
        row["intervention"].get("change", "indeterminate") for row in completed
    )
    actions = Counter(
        decision["action"]
        for row in completed
        for decision in row["update_decision"]["decisions"]
    )
    state_counts = Counter(
        assessment["status"]
        for row in completed
        for assessment in row["state_assessment"]["assessments"]
    )
    provider = [row for row in usage if int(row.get("request_count", 0)) == 1]
    cache_hits = [row for row in usage if row.get("cached") is True]
    prompt_tokens = sum(int(row.get("prompt_tokens") or 0) for row in provider)
    completion_tokens = sum(int(row.get("completion_tokens") or 0) for row in provider)
    cost = sum(float(row.get("cost_cny") or 0.0) for row in provider)
    latency = sum(float(row.get("latency_seconds") or 0.0) for row in provider)
    lines.extend(
        [
            "",
            "## 状态、更新与干预",
            "",
            f"- 状态判断：{dict(state_counts)}",
            f"- 更新动作：{dict(actions)}",
            f"- 干预变化：{dict(changes)}",
            f"- 待人工复核：{sum(row.get('manual_review_status') == 'pending' for row in completed)}题。",
            "",
            "## 调用与成本",
            "",
            f"- 本提交Provider请求：{len(provider)}次；此前保留请求：{prior_provider_requests}次；累计：{len(provider) + prior_provider_requests}次。",
            f"- 缓存命中：{len(cache_hits)}次。",
            f"- 输入词元：{prompt_tokens}；输出词元：{completion_tokens}。",
            f"- 累计延迟：{latency:.2f}秒。",
            f"- 按配置单价估算费用：{cost:.6f}元。",
            "",
            "## 证据边界",
            "",
            "本报告记录冻结12题开发样本上的先导观察。状态判断与更新动作是待复核判断；受控干预只用于结果依赖审计，不解释模型内部完整因果机制，也不构成强化学习更新方法的有效性结论。",
            "",
        ]
    )
    return "\n".join(lines)


def write_progress(
    output_root: Path,
    manifest: Mapping[str, Any],
    commit: str,
    config: PilotConfig,
) -> None:
    results = read_jsonl(output_root / "results.jsonl")
    failures = read_jsonl(output_root / "failures.jsonl")
    usage = read_jsonl(output_root / "usage.jsonl")
    progress = {
        "protocol_version": PROTOCOL_VERSION,
        "commit": commit,
        "completed": len([row for row in results if row.get("status") == "complete"]),
        "total": len(manifest["tasks"]),
        "failed_records": len(failures),
        "provider_requests": config.prior_provider_requests
        + sum(int(row.get("request_count", 0)) for row in usage),
        "updated_at": datetime.now(TZ8).isoformat(),
    }
    atomic_json(output_root / "progress.json", progress)
    if progress["completed"] % 3 == 0 or progress["completed"] == progress["total"]:
        atomic_text(
            FINAL_REPORT_PATH,
            aggregate_report(
                results,
                usage,
                commit=commit,
                prior_provider_requests=config.prior_provider_requests,
            ),
        )


def run_experiment(
    manifest_path: Path,
    key_pool_path: Path,
    *,
    cache_source: Path | None = None,
    prior_provider_requests: int = 0,
) -> Path:
    if git_status(ROOT).strip():
        raise PilotProtocolError("formal run requires a clean worktree")
    commit = git_commit(ROOT)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest["protocol_version"] != PROTOCOL_VERSION:
        raise PilotProtocolError("manifest protocol version mismatch")
    output_root = ROOT / "runs" / "scientific" / "finance_memory_state_pilot" / commit / "dev12"
    output_root.mkdir(parents=True, exist_ok=True)
    config = PilotConfig(prior_provider_requests=prior_provider_requests)
    atomic_json(output_root / "config.json", asdict(config))
    atomic_text(output_root / "git_commit.txt", commit + "\n")
    atomic_text(output_root / "protocol_version.txt", PROTOCOL_VERSION + "\n")
    atomic_json(output_root / "manifest.json", manifest)
    if cache_source is not None:
        source = cache_source.resolve()
        target = output_root / "cache" / "model_responses.jsonl"
        if not source.exists():
            raise PilotProtocolError(f"cache source does not exist: {source}")
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        atomic_json(
            output_root / "cache_import.json",
            {
                "source": str(source),
                "source_sha256": sha256_file(source),
                "target_sha256": sha256_file(target),
                "identity_rule": config.cache_policy,
            },
        )
    atomic_json(
        output_root / "progress_hook_manifest.json",
        {
            "task_title": "金融记忆状态可识别性12题先导实验",
            "process_ids": [os.getpid()],
            "poll_seconds": 5,
            "stall_warning_minutes": 20,
            "status_path": str(output_root / "progress_hook_status.json"),
            "stages": [
                {
                    "name": "完成逐题实验",
                    "kind": "jsonl_lines",
                    "path": str(output_root / "results.jsonl"),
                    "total": len(manifest["tasks"]),
                    "weight": 0.95,
                },
                {
                    "name": "生成累计报告",
                    "kind": "file_exists",
                    "path": str(FINAL_REPORT_PATH),
                    "total": 1,
                    "weight": 0.05,
                },
            ],
        },
    )
    router = ConcurrentSiliconFlowKeyRouter.from_file(
        key_pool_path, max_concurrency=config.max_concurrency
    )
    manager = JsonCallManager(router=router, output_root=output_root, config=config)
    results_path = output_root / "results.jsonl"
    failures_path = output_root / "failures.jsonl"
    completed = completed_task_ids(results_path)
    last_failure_type = None
    consecutive_systemic = 0
    for task in manifest["tasks"]:
        if task["task_id"] in completed:
            continue
        try:
            result = run_task(task, manager, output_root, config)
            append_jsonl(results_path, result)
            last_failure_type = None
            consecutive_systemic = 0
        except Exception as error:
            error_type = type(error).__name__
            append_jsonl(
                failures_path,
                {
                    "task_id": task["task_id"],
                    "error_type": error_type,
                    "status_code": getattr(error, "status_code", None),
                    "provider_requests": manager.provider_requests,
                    "occurred_at": datetime.now(TZ8).isoformat(),
                },
            )
            atomic_json(
                task_output_dir(output_root, task["task_id"]) / "status.json",
                {"task_id": task["task_id"], "status": "incomplete", "error_type": error_type},
            )
            if error_type == last_failure_type:
                consecutive_systemic += 1
            else:
                last_failure_type = error_type
                consecutive_systemic = 1
            if isinstance(error, (ChatLimitReached, NoAvailableSiliconFlowKey)) or consecutive_systemic >= 2:
                write_progress(output_root, manifest, commit, config)
                raise
        write_progress(output_root, manifest, commit, config)
    write_progress(output_root, manifest, commit, config)
    return output_root


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Prepare or run the frozen financial memory-state pilot."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare-only", action="store_true")
    mode.add_argument("--run", action="store_true")
    parser.add_argument(
        "--source-root",
        type=Path,
        default=Path(r"D:\Desktop\Study\0-Project\xiaoximian"),
    )
    parser.add_argument("--manifest", type=Path, default=MANIFEST_PATH)
    parser.add_argument(
        "--key-pool",
        type=Path,
        default=ROOT / ".local" / "siliconflow_api_keys.txt",
    )
    parser.add_argument("--cache-source", type=Path)
    parser.add_argument("--prior-provider-requests", type=int, default=0)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.prepare_only:
        manifest = prepare_data(args.source_root, args.manifest)
        print(
            json.dumps(
                {
                    "status": "prepared",
                    "manifest": str(args.manifest),
                    "tasks": len(manifest["tasks"]),
                    "manifest_hash": sha256_file(args.manifest),
                },
                ensure_ascii=False,
            )
        )
        return 0
    output_root = run_experiment(
        args.manifest,
        args.key_pool,
        cache_source=args.cache_source,
        prior_provider_requests=args.prior_provider_requests,
    )
    print(json.dumps({"status": "finished", "output_root": str(output_root)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
