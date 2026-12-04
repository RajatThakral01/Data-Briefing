"""Run a checked query in a throw-away DuckDB with no way out.

A fresh in-memory database per question holds only the table "data". File and
network access are switched off and the configuration is locked before the
query runs, and a timer interrupts anything slower than five seconds.
"""

from __future__ import annotations

import re
import threading

import duckdb
import pandas as pd

from app.ask.dataset import TABLE, Queryable
from app.ask.validator import CheckedQuery
from app.errors import AppError
from app.insights.metrics import MIN_GROUP_ROWS

TIMEOUT_SECONDS = 5.0
_PATH_RE = re.compile(r"(?:[A-Za-z]:)?[/\\][^\s\"']+")  # never echo local file paths


class QueryFailed(AppError):
    def __init__(self, reason: str) -> None:
        super().__init__("query_failed", reason, 400)
        self.reason = reason


def _microsecond_dates(frame: pd.DataFrame) -> pd.DataFrame:
    """DuckDB 2.0 mis-evaluates EXTRACT(...) filters on TIMESTAMP_NS; plain TIMESTAMP works."""
    dates = {
        name: "datetime64[us]"
        for name, dtype in frame.dtypes.items()
        if pd.api.types.is_datetime64_any_dtype(dtype) and getattr(dtype, "tz", None) is None
    }
    return frame.astype(dates) if dates else frame


def connect(frame: pd.DataFrame) -> duckdb.DuckDBPyConnection:
    frame = _microsecond_dates(frame)
    con = duckdb.connect(":memory:", config={"threads": 1, "memory_limit": "512MB"})
    con.register("_source", frame)
    con.execute(f'CREATE TABLE "{TABLE}" AS SELECT * FROM _source')
    con.unregister("_source")
    con.execute("SET enable_external_access = false")
    con.execute("SET lock_configuration = true")
    return con


def run(query: CheckedQuery, q: Queryable, *, timeout: float = TIMEOUT_SECONDS) -> pd.DataFrame:
    con = connect(q.frame)
    timer = threading.Timer(timeout, con.interrupt)
    timer.start()
    try:
        result = con.execute(query.sql).df()
    except duckdb.InterruptException:
        raise QueryFailed("The question needed too much work to answer. Try something narrower.") from None
    except duckdb.Error as exc:
        message = _PATH_RE.sub("<path>", str(exc).splitlines()[0])[:300]
        raise QueryFailed(message) from None
    finally:
        timer.cancel()
        con.close()
    if query.uses_private and query.count_column in result.columns:
        # Privacy: never show a figure about fewer than ten people or records.
        result = result[pd.to_numeric(result[query.count_column], errors="coerce") >= MIN_GROUP_ROWS]
    return result.reset_index(drop=True)
