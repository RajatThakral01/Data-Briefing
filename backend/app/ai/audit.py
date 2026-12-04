"""SQLite audit log of every Claude call.

Stores what the Settings panel shows: which step called the model, how long it
took, real token usage and cost, and whether it failed (with a plain-language
reason). Prompts and responses are deliberately not stored.
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config import settings

_lock = threading.Lock()
_initialised: set[Path] = set()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_calls (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ts            TEXT    NOT NULL,
    session_id    TEXT,
    step          TEXT    NOT NULL,
    model         TEXT    NOT NULL,
    latency_ms    INTEGER NOT NULL,
    input_tokens  INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd      REAL    NOT NULL DEFAULT 0,
    success       INTEGER NOT NULL,
    error         TEXT
);
CREATE INDEX IF NOT EXISTS ai_calls_session ON ai_calls(session_id);
"""


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    path = settings.audit_db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        if path not in _initialised:
            with _lock:
                conn.executescript(_SCHEMA)
                _initialised.add(path)
        yield conn
        conn.commit()
    finally:
        conn.close()


def cost_usd(input_tokens: int, output_tokens: int) -> float:
    return (
        input_tokens * settings.claude_input_price_per_mtok
        + output_tokens * settings.claude_output_price_per_mtok
    ) / 1_000_000


def record_call(
    *,
    step: str,
    session_id: str | None,
    latency_ms: float,
    input_tokens: int = 0,
    output_tokens: int = 0,
    success: bool,
    error: str | None = None,
) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT INTO ai_calls (ts, session_id, step, model, latency_ms, input_tokens,"
            " output_tokens, cost_usd, success, error) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                datetime.now(UTC).isoformat(timespec="seconds"),
                session_id,
                step,
                settings.claude_model,
                int(latency_ms),
                input_tokens,
                output_tokens,
                cost_usd(input_tokens, output_tokens),
                int(success),
                error,
            ),
        )


def usage_summary(session_id: str | None = None) -> dict[str, Any]:
    where, args = ("WHERE session_id = ?", (session_id,)) if session_id else ("", ())
    with _connect() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS calls, COALESCE(SUM(input_tokens),0) AS input_tokens,"
            " COALESCE(SUM(output_tokens),0) AS output_tokens, COALESCE(SUM(cost_usd),0) AS cost_usd,"
            " COALESCE(SUM(1 - success),0) AS failures, COALESCE(AVG(latency_ms),0) AS avg_latency_ms"
            f" FROM ai_calls {where}",
            args,
        ).fetchone()
    return {
        "model": settings.claude_model,
        "calls": row["calls"],
        "input_tokens": row["input_tokens"],
        "output_tokens": row["output_tokens"],
        "cost_usd": round(row["cost_usd"], 6),
        "failures": row["failures"],
        "avg_latency_ms": int(row["avg_latency_ms"]),
    }


def list_calls(
    session_id: str | None = None, *, failures_only: bool = False, limit: int = 200
) -> list[dict[str, Any]]:
    clauses, args = [], []
    if session_id:
        clauses.append("session_id = ?")
        args.append(session_id)
    if failures_only:
        clauses.append("success = 0")
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with _connect() as conn:
        rows = conn.execute(
            f"SELECT * FROM ai_calls {where} ORDER BY id DESC LIMIT ?",
            (*args, max(1, min(limit, 1000))),
        ).fetchall()
    return [
        {**dict(row), "success": bool(row["success"]), "cost_usd": round(row["cost_usd"], 6)} for row in rows
    ]


def calls_for(session_id: str, step: str) -> int:
    """How many times one step called Claude for one session (failures included)."""
    with _connect() as conn:
        row = conn.execute(
            "SELECT COUNT(*) FROM ai_calls WHERE session_id = ? AND step = ?", (session_id, step)
        ).fetchone()
    return int(row[0])


def spent_today() -> float:
    """Total Claude cost since midnight UTC, in USD."""
    start = datetime.now(UTC).strftime("%Y-%m-%dT00:00:00")
    with _connect() as conn:
        row = conn.execute(
            "SELECT COALESCE(SUM(cost_usd), 0) FROM ai_calls WHERE ts >= ?", (start,)
        ).fetchone()
    return float(row[0])
