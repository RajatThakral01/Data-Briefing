"""Per-analysis session storage on disk.

Each session is a folder under ``data/sessions/<id>/`` holding:

- ``meta.json``          small metadata (file name, source, row/column counts, timestamps)
- ``<name>.parquet``     DataFrames (the raw upload, the cleaned data, ...)
- ``<name>.json``        pipeline artefacts (column profiles, findings, ...)

Disk storage keeps DataFrames' types, survives restarts, and lets DuckDB query
the Parquet files directly. Sessions expire after ``SESSION_TTL_HOURS``.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import pandas as pd

from app.config import settings
from app.errors import SessionExpiredError

_ID_RE = re.compile(r"^[0-9a-f]{32}$")

_locks: dict[str, threading.RLock] = {}
_locks_guard = threading.Lock()


def lock(session_id: str) -> threading.RLock:
    """One lock per session, for read-change-save steps (a fix decision, a column edit, building the plan):
    two quick clicks must not both load the same plan and have the last save silently win. Re-entrant,
    because building the plan builds the profile first. One process serves the app, so a thread lock is
    enough."""
    with _locks_guard:
        if len(_locks) > 5000:  # drop locks of long-gone sessions; none is held for long
            _locks.clear()
        return _locks.setdefault(session_id, threading.RLock())


RAW_FRAME = "raw"


def _root() -> Path:
    path = settings.sessions_dir
    path.mkdir(parents=True, exist_ok=True)
    return path


def _dir(session_id: str) -> Path:
    # The id comes from the URL: validate it before it touches the filesystem.
    if not _ID_RE.match(session_id or ""):
        raise SessionExpiredError()
    return _root() / session_id


def _replace(tmp: str, path: Path, attempts: int = 40) -> None:
    """``os.replace``, retried briefly: on Windows it fails with "Access is denied" while another
    thread has the target open for reading (e.g. a progress poll reading the status file)."""
    for attempt in range(attempts):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.025)


def _atomic_write(path: Path, data: bytes) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        _replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _is_expired(meta: dict[str, Any]) -> bool:
    return time.time() - meta.get("created_at", 0) > settings.session_ttl_seconds


def create_session(df: pd.DataFrame, *, filename: str, source: str) -> dict[str, Any]:
    cleanup_expired()
    session_id = uuid.uuid4().hex
    folder = _root() / session_id
    folder.mkdir(parents=True)
    meta = {
        "session_id": session_id,
        "filename": filename,
        "source": source,
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "created_at": time.time(),
    }
    # meta.json first: a folder without it looks abandoned to cleanup_expired().
    _atomic_write(folder / "meta.json", json.dumps(meta).encode())
    try:
        save_frame(session_id, RAW_FRAME, df, _folder=folder)
    except Exception:
        delete_session(session_id)
        raise
    return meta


def get_meta(session_id: str) -> dict[str, Any]:
    path = _dir(session_id) / "meta.json"
    if not path.exists():
        raise SessionExpiredError()
    meta = json.loads(path.read_text())
    if _is_expired(meta):
        delete_session(session_id)
        raise SessionExpiredError()
    return meta


def save_frame(session_id: str, name: str, df: pd.DataFrame, *, _folder: Path | None = None) -> None:
    folder = _folder or _dir(session_id)
    buffer = df.to_parquet(index=False)
    _atomic_write(folder / f"{name}.parquet", buffer)


def frame_path(session_id: str, name: str) -> Path:
    get_meta(session_id)
    return _dir(session_id) / f"{name}.parquet"


def load_frame(session_id: str, name: str = RAW_FRAME) -> pd.DataFrame:
    path = frame_path(session_id, name)
    if not path.exists():
        raise SessionExpiredError()
    return pd.read_parquet(path)


def has_frame(session_id: str, name: str) -> bool:
    return frame_path(session_id, name).exists()


def save_json(session_id: str, name: str, value: Any) -> None:
    get_meta(session_id)
    _atomic_write(_dir(session_id) / f"{name}.json", json.dumps(value, default=str).encode())


def load_json(session_id: str, name: str, default: Any = None) -> Any:
    get_meta(session_id)
    path = _dir(session_id) / f"{name}.json"
    if not path.exists():
        return default
    return json.loads(path.read_text())


def delete_session(session_id: str) -> None:
    if _ID_RE.match(session_id or ""):
        shutil.rmtree(_root() / session_id, ignore_errors=True)


# A folder without meta.json is either being created right now by another request or was abandoned
# by a crash; only the second is old.
ABANDONED_AFTER_SECONDS = 600


def _abandoned(folder: Path) -> bool:
    try:
        return time.time() - folder.stat().st_mtime > ABANDONED_AFTER_SECONDS
    except OSError:
        return False


def cleanup_expired() -> int:
    removed = 0
    for folder in _root().iterdir():
        # Only folders this module made: if DATA_DIR ever points somewhere shared, other folders are safe.
        if not _ID_RE.match(folder.name) or folder.is_symlink() or not folder.is_dir():
            continue
        meta_path = folder / "meta.json"
        try:
            meta = json.loads(meta_path.read_text())
        except (OSError, json.JSONDecodeError):
            meta = {}
        if (not meta and _abandoned(folder)) or (meta and _is_expired(meta)):
            shutil.rmtree(folder, ignore_errors=True)
            removed += 1
    return removed


def delete_json(session_id: str, name: str) -> None:
    get_meta(session_id)
    (_dir(session_id) / f"{name}.json").unlink(missing_ok=True)


def delete_frame(session_id: str, name: str) -> None:
    get_meta(session_id)
    (_dir(session_id) / f"{name}.parquet").unlink(missing_ok=True)
