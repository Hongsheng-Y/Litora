"""Litora's measured token usage, by local calendar period."""

from __future__ import annotations

import logging
import os
import sqlite3
from collections.abc import Mapping
from contextlib import closing, contextmanager
from datetime import date
from pathlib import Path

from .runtime import data_dir

_LOG = logging.getLogger(__name__)
_METRICS = ("input_tokens", "output_tokens", "total_tokens", "requests", "missing")
_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS daily (
    day TEXT PRIMARY KEY,
    input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    total_tokens INTEGER NOT NULL,
    requests INTEGER NOT NULL,
    missing INTEGER NOT NULL
)
"""
_UPSERT = """
INSERT INTO daily VALUES (?, ?, ?, ?, 1, ?)
ON CONFLICT(day) DO UPDATE SET
    input_tokens = daily.input_tokens + excluded.input_tokens,
    output_tokens = daily.output_tokens + excluded.output_tokens,
    total_tokens = daily.total_tokens + excluded.total_tokens,
    requests = daily.requests + 1,
    missing = daily.missing + excluded.missing
"""


def _db_path() -> Path:
    override = os.environ.get("LITORA_TOKEN_USAGE_DIR", "").strip()
    root = Path(override).expanduser().resolve() if override else data_dir()
    return root / "token_usage.sqlite3"


def _field(value: object, name: str) -> object:
    return value.get(name) if isinstance(value, Mapping) else getattr(value, name, None)


def _number(value: object, *fields: str) -> int | None:
    for field in fields:
        amount = _field(value, field)
        if type(amount) is int and 0 <= amount < 2**63:
            return amount
    return None


def _counts(response: object, *, embedding: bool) -> tuple[int | None, int | None, int | None]:
    usage = _field(response, "usage")
    if usage is None:
        usage = response
    input_tokens = _number(usage, "input_tokens", "prompt_tokens", "prompt_eval_count")
    output_tokens = _number(usage, "output_tokens", "completion_tokens", "eval_count")
    total_tokens = _number(usage, "total_tokens")
    if embedding:
        # Embedding usage describes only input; there is no generated text.
        output_tokens = 0 if output_tokens is None else output_tokens
        if input_tokens is None and output_tokens == 0:
            input_tokens = total_tokens
    elif input_tokens is not None:
        # Anthropic reports cache reads/creation separately from other input.
        input_tokens += (_number(usage, "cache_read_input_tokens") or 0) + (
            _number(usage, "cache_creation_input_tokens") or 0
        )
    return input_tokens, output_tokens, total_tokens


@contextmanager
def track_request(*, embedding: bool = False):
    """Record one attempted model call, collecting any actual usage it returns.

    The callback accepts an SDK/API response or usage fields; it retains only
    numeric counts. Streams may call it repeatedly with cumulative usage.
    """
    local_day = date.today().isoformat()
    input_tokens, output_tokens, total_tokens = None, None, None

    def capture(response: object) -> None:
        nonlocal input_tokens, output_tokens, total_tokens
        reported_input, reported_output, reported_total = _counts(response, embedding=embedding)
        if reported_input is not None:
            input_tokens = reported_input
        if reported_output is not None:
            output_tokens = reported_output
        if reported_total is not None:
            total_tokens = reported_total

    try:
        yield capture
    finally:
        if total_tokens is None and input_tokens is not None and output_tokens is not None:
            total_tokens = input_tokens + output_tokens
        counts = (input_tokens, output_tokens, total_tokens)
        try:
            path = _db_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(path, timeout=5)) as conn, conn:
                conn.execute(_CREATE_TABLE)
                conn.execute(_UPSERT, (local_day, *(n or 0 for n in counts), int(None in counts)))
        except (OSError, sqlite3.Error, OverflowError):
            _LOG.warning("Could not save Litora token usage.")


def tracked_call(function, /, *args, embedding: bool = False, **kwargs):
    """Capture SDK responses before callers parse, transform or discard them."""
    with track_request(embedding=embedding) as capture:
        response = function(*args, **kwargs)
        capture(response)
        return response


def snapshot() -> dict:
    """Return current totals and ordered historical buckets for day/month/year."""
    today = date.today().isoformat()
    path = _db_path()
    rows = []
    if path.exists():
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)) as conn:
            if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='daily'").fetchone():
                rows = conn.execute("SELECT * FROM daily WHERE day <= ? ORDER BY day", (today,)).fetchall()

    result = {"buckets": {}}
    for period, width in (("day", 10), ("month", 7), ("year", 4)):
        aggregated = {}
        for local_day, *amounts in rows:
            bucket = aggregated.setdefault(local_day[:width], dict.fromkeys(_METRICS, 0))
            for field, amount in zip(_METRICS, amounts):
                bucket[field] += amount
        current = today[:width]
        aggregated.setdefault(current, dict.fromkeys(_METRICS, 0))
        result[period] = {"period": current, **aggregated[current]}
        result["buckets"][period] = [{"period": key, **value} for key, value in aggregated.items()]
    return result
