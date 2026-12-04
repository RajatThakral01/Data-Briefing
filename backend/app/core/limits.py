"""Public-demo protection: per-visitor daily limits and a global daily AI spend cap.

Visitors are told apart by a salted hash of their IP address; the address itself
is never stored. Counters live in the same SQLite file as the audit log, one row
per visitor, UTC day and kind, and are kept for two days.
"""

from __future__ import annotations

import hashlib
import sqlite3
import threading
import time
from datetime import UTC, datetime, timedelta

from fastapi import Request

from app.ai import audit
from app.config import settings
from app.errors import AppError

_lock = threading.Lock()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS usage_counters (
    day     TEXT    NOT NULL,
    visitor TEXT    NOT NULL,
    kind    TEXT    NOT NULL,
    count   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, visitor, kind)
);
"""

KINDS = {
    "files": ("limit_files_per_day", "new files"),
    "analyses": ("limit_analyses_per_day", "report runs"),
    "questions": ("limit_questions_per_day", "questions"),
}


class LimitReached(AppError):
    def __init__(self, limit: int, noun: str) -> None:
        super().__init__(
            "limit_reached",
            f"This demo allows {limit} {noun} a day and you've used them all. "
            "Please come back tomorrow, or get in touch for a full version.",
            429,
        )


def _today() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


def client_ip(request: Request) -> str:
    """The visitor's address. Behind our reverse proxy (TRUST_PROXY=true) it is the last X-Forwarded-For
    entry: the proxy added that one itself, while anything before it is whatever the client sent."""
    if settings.trust_proxy:
        forwarded = request.headers.get("x-forwarded-for", "")
        last = forwarded.split(",")[-1].strip()
        if last:
            return last
    return request.client.host if request.client else "unknown"


def visitor_id(request: Request) -> str:
    raw = f"{settings.limits_salt}|{client_ip(request)}".encode()
    return hashlib.sha256(raw).hexdigest()[:16]


def _connect() -> sqlite3.Connection:
    path = settings.audit_db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10, isolation_level=None)
    conn.executescript(_SCHEMA)
    return conn


def _limit(kind: str) -> int:
    return int(getattr(settings, KINDS[kind][0]))


def check_and_count(request: Request, kind: str) -> None:
    """Count one use of ``kind`` for this visitor, or raise ``LimitReached`` if none are left."""
    limit = _limit(kind)
    if limit <= 0:
        return
    visitor, day = visitor_id(request), _today()
    with _lock:
        conn = _connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT count FROM usage_counters WHERE day=? AND visitor=? AND kind=?", (day, visitor, kind)
            ).fetchone()
            used = row[0] if row else 0
            if used >= limit:
                conn.execute("ROLLBACK")
                raise LimitReached(limit, KINDS[kind][1])
            conn.execute(
                "INSERT INTO usage_counters (day, visitor, kind, count) VALUES (?,?,?,1)"
                " ON CONFLICT(day, visitor, kind) DO UPDATE SET count = count + 1",
                (day, visitor, kind),
            )
            old = (datetime.now(UTC) - timedelta(days=2)).strftime("%Y-%m-%d")
            conn.execute("DELETE FROM usage_counters WHERE day < ?", (old,))
            conn.execute("COMMIT")
        finally:
            conn.close()


def remaining(request: Request) -> dict[str, int | None]:
    """What this visitor has left today; None means unlimited."""
    visitor, day = visitor_id(request), _today()
    conn = _connect()
    try:
        used = dict(
            conn.execute(
                "SELECT kind, count FROM usage_counters WHERE day=? AND visitor=?", (day, visitor)
            ).fetchall()
        )
    finally:
        conn.close()
    out: dict[str, int | None] = {}
    for kind in KINDS:
        limit = _limit(kind)
        out[kind] = None if limit <= 0 else max(0, limit - used.get(kind, 0))
    return out


# ── Global spend cap ─────────────────────────────────────────────────────────

_SPEND_CACHE_SECONDS = 30.0
_spend_cache: tuple[float, float] = (0.0, -1e9)  # (value, checked_at)


def reset_spend_cache() -> None:
    global _spend_cache
    _spend_cache = (0.0, -1e9)


def over_spend_cap() -> bool:
    global _spend_cache
    cap = settings.daily_spend_cap_usd
    if cap <= 0:
        return False
    value, checked = _spend_cache
    now = time.monotonic()
    if now - checked > _SPEND_CACHE_SECONDS:
        value = audit.spent_today()
        _spend_cache = (value, now)
    return value >= cap


def ai_available() -> bool:
    return settings.ai_enabled and not over_spend_cap()
