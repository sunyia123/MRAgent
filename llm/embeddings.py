# global_methods.py

import os
import json
import time
from pathlib import Path
from typing import List, Sequence, Optional

# OpenAI Python SDK v1.x
# pip install openai>=1.0.0
from openai import OpenAI
from openai._exceptions import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    RateLimitError,
)


# embedding via an OpenAI-compatible endpoint
from dotenv import load_dotenv
load_dotenv()  # read API key from .env
EMBED_API_KEY = os.getenv("EMBEDDING_API_KEY") or os.getenv("OPENROUTER_API_KEY")
EMBED_BASE_URL = os.getenv("EMBEDDING_BASE_URL", "https://openrouter.ai/api/v1")
EMBED_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-large")
os.environ["OPENAI_API_KEY"] = EMBED_API_KEY or ""  # for set_openai_key() validation

# optional helper
def set_openai_key(key_env: str = "OPENAI_API_KEY") -> None:
    """
    Read the OpenAI key from the environment; you may also set os.environ[key_env] beforehand.
    """

    api_key = os.getenv(key_env, "").strip()
    if not api_key:
        raise RuntimeError(
            f"{key_env} is empty. Please export your OpenAI API key, e.g. "
            f'export {key_env}="sk-..."'
        )


def get_openai_embedding(
    texts: Sequence[str],
    model: Optional[str] = None,
    *,
    api_key: Optional[str] = None,
    batch_size: int = 96,
    max_retries: int = 5,
    initial_backoff: float = 1.0,
    timeout: Optional[float] = 60.0,
) -> List[List[float]]:
    """
    Embed a batch of texts; returns a 2D array aligned 1:1 with the input (list of list of float).

    Args:
    ----
    texts : Sequence[str]
        List of texts to encode; sent in batches, order preserved.
    model : str
        OpenAI embedding model name, common choices:
        - "text-embedding-3-small"   # 1536-d, cheaper
        - "text-embedding-3-large"   # 3072-d, higher quality
    batch_size : int
        Items per request batch; tune to your rate/memory/timeout.
    max_retries : int
        Max retries per batch (exponential backoff).
    initial_backoff : float
        Initial retry wait in seconds, doubled each time.
    timeout : Optional[float]
        Per-request HTTP timeout in seconds; None means no limit.

    Returns:
    ----
    List[List[float]]
        Embeddings of shape (len(texts), dim).
    """
    if not isinstance(texts, (list, tuple)):
        raise TypeError("texts must be a list/tuple of strings")
    effective_model = model or EMBED_MODEL

    # preprocess: replace newlines with spaces to avoid length/format issues
    clean_texts = [("" if t is None else str(t)).replace("\n", " ").strip() for t in texts]

    client = OpenAI(
        timeout=timeout,
        api_key=api_key or EMBED_API_KEY,
        base_url=EMBED_BASE_URL,
    )

    embeddings: List[List[float]] = []
    n = len(clean_texts)
    if n == 0:
        return embeddings

    # request in batches, preserving order
    for start in range(0, n, batch_size):
        batch = clean_texts[start : start + batch_size]

        # exponential-backoff retry
        attempt = 0
        backoff = initial_backoff
        while True:
            started_at = time.perf_counter()
            try:
                resp = client.embeddings.create(model=effective_model, input=batch)
                usage_path = (
                    os.getenv("EXPERIENCE_EMBEDDING_USAGE_LOG_PATH")
                    or os.getenv("P3_EMBEDDING_USAGE_LOG_PATH", "")
                ).strip()
                if usage_path:
                    usage = getattr(resp, "usage", None)
                    record = {
                        "task_id": os.getenv(
                            "EXPERIENCE_EMBEDDING_TASK_ID",
                            os.getenv("P3_EMBEDDING_TASK_ID", "unscoped"),
                        ),
                        "role": (
                            "embedding"
                            if os.getenv("EXPERIENCE_EMBEDDING_USAGE_LOG_PATH")
                            else "shared_preprocess_embedding"
                        ),
                        "request_count": 1,
                        "prompt_tokens": getattr(usage, "prompt_tokens", None),
                        "completion_tokens": 0,
                        "retries": 0,
                        "latency_seconds": time.perf_counter() - started_at,
                        "model": effective_model,
                        "status": "succeeded",
                        "error_type": None,
                        "status_code": None,
                        "evidence_target": (
                            os.getenv("EXPERIENCE_EMBEDDING_EVIDENCE_TARGET")
                            if os.getenv("EXPERIENCE_EMBEDDING_USAGE_LOG_PATH")
                            else None
                        ),
                        "cost_cny": getattr(usage, "cost_cny", None),
                    }
                    usage_file = Path(usage_path)
                    usage_file.parent.mkdir(parents=True, exist_ok=True)
                    with usage_file.open("a", encoding="utf-8", newline="\n") as output:
                        output.write(json.dumps(record, ensure_ascii=False) + "\n")
                        output.flush()
                # resp.data order matches the input
                for item in resp.data:
                    embeddings.append(item.embedding)
                break  # success; exit the retry loop

            except (
                RateLimitError,
                APIStatusError,
                APIConnectionError,
                APITimeoutError,
                TimeoutError,
            ) as e:
                usage_path = (
                    os.getenv("EXPERIENCE_EMBEDDING_USAGE_LOG_PATH")
                    or os.getenv("P3_EMBEDDING_USAGE_LOG_PATH", "")
                ).strip()
                if usage_path:
                    record = {
                        "task_id": os.getenv(
                            "EXPERIENCE_EMBEDDING_TASK_ID",
                            os.getenv("P3_EMBEDDING_TASK_ID", "unscoped"),
                        ),
                        "role": (
                            "embedding"
                            if os.getenv("EXPERIENCE_EMBEDDING_USAGE_LOG_PATH")
                            else "shared_preprocess_embedding"
                        ),
                        "request_count": 1,
                        "prompt_tokens": None,
                        "completion_tokens": None,
                        "retries": 0,
                        "latency_seconds": time.perf_counter() - started_at,
                        "model": effective_model,
                        "status": "failed",
                        "error_type": type(e).__name__,
                        "status_code": getattr(e, "status_code", None),
                        "evidence_target": (
                            os.getenv("EXPERIENCE_EMBEDDING_EVIDENCE_TARGET")
                            if os.getenv("EXPERIENCE_EMBEDDING_USAGE_LOG_PATH")
                            else None
                        ),
                        "cost_cny": None,
                    }
                    usage_file = Path(usage_path)
                    usage_file.parent.mkdir(parents=True, exist_ok=True)
                    with usage_file.open("a", encoding="utf-8", newline="\n") as output:
                        output.write(json.dumps(record, ensure_ascii=False) + "\n")
                        output.flush()
                status_code = getattr(e, "status_code", None)
                retryable = (
                    status_code == 429
                    or isinstance(e, (APIConnectionError, APITimeoutError, TimeoutError))
                    or (
                        isinstance(status_code, int)
                        and 500 <= status_code <= 599
                    )
                )
                if not retryable:
                    raise RuntimeError(
                        "non-retryable embedding request error "
                        f"at batch [{start}:{start+len(batch)}]: {e}"
                    ) from e
                attempt += 1
                if attempt > max_retries:
                    # return partial results and the error position for the caller to debug
                    raise RuntimeError(
                        f"OpenAI embedding request failed after {max_retries} retries "
                        f"at batch [{start}:{start+len(batch)}]: {e}"
                    ) from e
                # wait then retry
                time.sleep(backoff)
                backoff *= 2.0  # exponential backoff

    # assert length match (defensive)
    if len(embeddings) != n:
        raise RuntimeError(
            f"Embedding count mismatch: got {len(embeddings)} for {n} inputs."
        )
    return embeddings
