"""Public-demo protection: per-visitor daily limits and the global spend cap."""

from __future__ import annotations

import sqlite3
import time

import pytest
from pydantic import BaseModel

from app.ai import audit, client
from app.config import settings
from app.core import limits


def _sample(api, headers=None):
    return api.post("/api/datasets/samples/saas_churn", headers=headers or {})


def test_files_limit_returns_a_plain_429(api, monkeypatch):
    monkeypatch.setattr(settings, "limit_files_per_day", 2)
    assert _sample(api).status_code == 200
    assert _sample(api).status_code == 200
    blocked = _sample(api)
    assert blocked.status_code == 429
    error = blocked.json()["error"]
    assert error["code"] == "limit_reached"
    assert "2 new files a day" in error["message"]


def test_zero_means_unlimited(api):
    for _ in range(5):
        assert _sample(api).status_code == 200
    assert api.get("/api/limits").json()["remaining"]["files"] is None


def test_limits_endpoint_counts_down(api, monkeypatch):
    monkeypatch.setattr(settings, "limit_files_per_day", 3)
    monkeypatch.setattr(settings, "limit_questions_per_day", 5)
    _sample(api)
    body = api.get("/api/limits").json()
    assert body["remaining"]["files"] == 2
    assert body["remaining"]["questions"] == 5
    assert body["per_day"]["files"] == 3
    assert body["ai_available"] is True
    assert body["model"] == settings.claude_model


def test_raw_ip_is_never_stored(api, monkeypatch):
    monkeypatch.setattr(settings, "limit_files_per_day", 5)
    _sample(api)
    conn = sqlite3.connect(settings.audit_db_path)
    rows = conn.execute("SELECT visitor FROM usage_counters").fetchall()
    conn.close()
    assert rows and all(len(r[0]) == 16 and "testclient" not in r[0] for r in rows)


def test_forwarded_for_only_counts_when_trusted(api, monkeypatch):
    monkeypatch.setattr(settings, "limit_files_per_day", 1)
    assert _sample(api, {"X-Forwarded-For": "1.1.1.1"}).status_code == 200
    # Not trusted: a different header is the same visitor, so the limit holds.
    assert _sample(api, {"X-Forwarded-For": "2.2.2.2"}).status_code == 429

    monkeypatch.setattr(settings, "trust_proxy", True)
    assert _sample(api, {"X-Forwarded-For": "3.3.3.3"}).status_code == 200
    assert _sample(api, {"X-Forwarded-For": "3.3.3.3"}).status_code == 429
    assert _sample(api, {"X-Forwarded-For": "4.4.4.4"}).status_code == 200
    # The proxy adds the real address last; whatever the client put in front of it is ignored.
    assert _sample(api, {"X-Forwarded-For": "9.9.9.9, 3.3.3.3"}).status_code == 429


def test_question_limit(api, monkeypatch):
    monkeypatch.setattr(settings, "ai_enabled", False)
    sid = _sample(api).json()["session_id"]
    monkeypatch.setattr(settings, "limit_questions_per_day", 1)
    assert api.post(f"/api/datasets/{sid}/ask", json={"question": "How many customers?"}).status_code == 200
    blocked = api.post(f"/api/datasets/{sid}/ask", json={"question": "How many customers?"})
    assert blocked.status_code == 429
    assert "questions a day" in blocked.json()["error"]["message"]


def test_finished_analysis_does_not_count_again(api, monkeypatch):
    monkeypatch.setattr(settings, "ai_enabled", False)
    monkeypatch.setattr(settings, "limit_analyses_per_day", 1)
    sid = _sample(api).json()["session_id"]
    assert api.post(f"/api/datasets/{sid}/analysis").status_code == 202
    for _ in range(300):
        if api.get(f"/api/datasets/{sid}/analysis/status").json()["state"] == "done":
            break
        time.sleep(0.1)
    # Already done: returns the result's status, no new run, no new count.
    assert api.post(f"/api/datasets/{sid}/analysis").status_code == 202
    other = _sample(api).json()["session_id"]
    assert api.post(f"/api/datasets/{other}/analysis").status_code == 429


class _Answer(BaseModel):
    value: int


def test_spend_cap_stops_calls_and_records_why(fake_claude, monkeypatch):
    audit.record_call(step="x", session_id=None, latency_ms=1, input_tokens=10_000_000, success=True)
    monkeypatch.setattr(settings, "daily_spend_cap_usd", 0.5)
    limits.reset_spend_cache()
    with pytest.raises(client.AIUnavailableError) as exc:
        client.generate_structured(step="t", prompt="hello", schema=_Answer)
    assert "today's AI limit" in exc.value.message
    assert fake_claude.calls == []
    assert audit.list_calls(failures_only=True)[0]["error"] == "Daily demo budget reached."
    assert limits.ai_available() is False


def test_under_the_cap_calls_go_through(fake_claude, monkeypatch):
    from tests.conftest import fake_response

    monkeypatch.setattr(settings, "daily_spend_cap_usd", 5.0)
    limits.reset_spend_cache()
    fake_claude.queue(fake_response(parsed=_Answer(value=1)))
    assert client.generate_structured(step="t", prompt="hello", schema=_Answer).value == 1


def test_analysis_still_completes_over_the_cap(api, monkeypatch):
    audit.record_call(step="x", session_id=None, latency_ms=1, input_tokens=10_000_000, success=True)
    monkeypatch.setattr(settings, "daily_spend_cap_usd", 0.5)
    limits.reset_spend_cache()
    sid = _sample(api).json()["session_id"]
    api.post(f"/api/datasets/{sid}/analysis")
    for _ in range(300):
        state = api.get(f"/api/datasets/{sid}/analysis/status").json()["state"]
        if state in ("done", "error"):
            break
        time.sleep(0.1)
    assert state == "done"
    assert api.get(f"/api/datasets/{sid}/analysis").json()["briefing"]["generated_by"] == "template"
