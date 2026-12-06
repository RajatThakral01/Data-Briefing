from __future__ import annotations

import os
import time

import pandas as pd
import pytest

from app.config import settings
from app.core import sessions
from app.errors import SessionExpiredError


def _df() -> pd.DataFrame:
    return pd.DataFrame({"city": pd.array(["Pune", None], dtype="string"), "sales": [1.5, 2.0]})


def test_round_trip_keeps_types():
    meta = sessions.create_session(_df(), filename="x.csv", source="upload")
    loaded = sessions.load_frame(meta["session_id"])
    assert str(loaded["city"].dtype) == "string"
    assert loaded["city"].isna().sum() == 1
    assert loaded["sales"].tolist() == [1.5, 2.0]
    assert sessions.get_meta(meta["session_id"])["rows"] == 2


def test_json_artefacts():
    sid = sessions.create_session(_df(), filename="x.csv", source="upload")["session_id"]
    assert sessions.load_json(sid, "profiles") is None
    sessions.save_json(sid, "profiles", {"a": 1})
    assert sessions.load_json(sid, "profiles") == {"a": 1}


@pytest.mark.parametrize("bad_id", ["../../etc", "", "abc", "Z" * 32])
def test_rejects_unsafe_ids(bad_id):
    with pytest.raises(SessionExpiredError):
        sessions.get_meta(bad_id)


def test_expired_sessions_are_removed(monkeypatch):
    sid = sessions.create_session(_df(), filename="x.csv", source="upload")["session_id"]
    monkeypatch.setattr(settings, "session_ttl_seconds", -1)
    with pytest.raises(SessionExpiredError):
        sessions.get_meta(sid)
    assert not (settings.sessions_dir / sid).exists()


def test_cleanup_expired(monkeypatch):
    sessions.create_session(_df(), filename="x.csv", source="upload")
    monkeypatch.setattr(settings, "session_ttl_seconds", -1)
    assert sessions.cleanup_expired() == 1


def test_cleanup_spares_a_session_being_created():
    """Regression: a concurrent upload's folder has no meta.json for a moment and must survive."""
    in_progress = sessions._root() / ("a" * 32)
    in_progress.mkdir()
    assert sessions.cleanup_expired() == 0
    assert in_progress.exists()


def test_cleanup_removes_an_old_abandoned_folder():
    abandoned = sessions._root() / ("b" * 32)
    abandoned.mkdir()
    old = time.time() - sessions.ABANDONED_AFTER_SECONDS - 60
    os.utime(abandoned, (old, old))
    assert sessions.cleanup_expired() == 1
    assert not abandoned.exists()


def test_cleanup_leaves_folders_it_did_not_make():
    """Safety: only session folders (32 hex characters) are ever deleted, however old the others are."""
    old = time.time() - sessions.ABANDONED_AFTER_SECONDS - 60
    others = [sessions._root() / name for name in ("My Documents", "B" * 32, "c" * 31, "d" * 33)]
    for folder in others:
        folder.mkdir()
        os.utime(folder, (old, old))
    assert sessions.cleanup_expired() == 0
    assert all(folder.exists() for folder in others)


def test_save_retries_while_the_file_is_busy(monkeypatch):
    """On Windows, replacing a file another thread is reading fails for a moment; the save waits it out."""
    meta = sessions.create_session(_df(), filename="x.csv", source="upload")
    real_replace = os.replace
    failures = iter([True, True, False])

    def flaky_replace(src, dst):
        if next(failures):
            raise PermissionError("Access is denied")
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", flaky_replace)
    monkeypatch.setattr(time, "sleep", lambda _: None)
    sessions.save_json(meta["session_id"], "status", {"state": "running"})
    assert sessions.load_json(meta["session_id"], "status") == {"state": "running"}


def test_save_gives_up_if_the_file_stays_busy(monkeypatch):
    meta = sessions.create_session(_df(), filename="x.csv", source="upload")

    def always_busy(src, dst):
        raise PermissionError("Access is denied")

    monkeypatch.setattr(os, "replace", always_busy)
    monkeypatch.setattr(time, "sleep", lambda _: None)
    with pytest.raises(PermissionError):
        sessions.save_json(meta["session_id"], "status", {"state": "running"})
    folder = settings.sessions_dir / meta["session_id"]
    assert not list(folder.glob(".tmp-*"))  # the temporary file is cleaned up
