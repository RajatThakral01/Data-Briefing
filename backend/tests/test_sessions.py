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
