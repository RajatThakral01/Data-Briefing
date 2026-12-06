from __future__ import annotations

import json
import time

from app.api import analysis as analysis_api
from app.core import sessions
from app.core.files import load_table
from app.core.samples import SAMPLES, read_sample_bytes
from app.pipeline import artefacts
from app.pipeline.cleaning import AIMergeSuggestions
from tests.conftest import fake_response
from tests.test_column_intelligence import understanding_from_rules


def _start(api, fake_claude, sample_id="saas_churn", *, briefing_ok=False) -> str:
    sid = api.post(f"/api/datasets/samples/{sample_id}").json()["session_id"]
    df = load_table(read_sample_bytes(SAMPLES[sample_id]))
    fake_claude.queue(fake_response(parsed=understanding_from_rules(df)))  # column intelligence
    fake_claude.queue(fake_response(parsed=AIMergeSuggestions(groups=[])))  # merge suggestions
    fake_claude.queue(fake_response(stop_reason="refusal"))  # briefing -> template
    return sid


def _events(api, sid) -> list[tuple[str, dict]]:
    events = []
    with api.stream("GET", f"/api/datasets/{sid}/analysis/events") as response:
        assert response.headers["content-type"].startswith("text/event-stream")
        name = None
        for line in response.iter_lines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                events.append((name, json.loads(line[6:])))
    return events


def _wait(api, sid, timeout=60) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        status = api.get(f"/api/datasets/{sid}/analysis/status").json()
        if status["state"] in ("done", "error"):
            return status
        time.sleep(0.1)
    raise AssertionError("analysis did not finish")


def test_analysis_flow_with_progress_events(api, fake_claude):
    sid = _start(api, fake_claude)
    assert api.get(f"/api/datasets/{sid}/analysis/status").json()["state"] == "idle"
    assert api.get(f"/api/datasets/{sid}/analysis").status_code == 404

    started = api.post(f"/api/datasets/{sid}/analysis")
    assert started.status_code == 202 and started.json()["state"] == "running"
    events = _events(api, sid)
    assert events[-1][0] == "done"
    assert all(step["done"] for step in events[-1][1]["steps"])
    # Each finished step carries a short fact for the progress page.
    details = {step["name"]: step["detail"] for step in events[-1][1]["steps"]}
    assert details["profile"].startswith(("1", "2", "3", "4", "5", "6", "7", "8", "9"))
    assert "column" in details["profile"]
    assert details["cleaning"]
    assert "pattern" in details["patterns"]
    assert details["drivers"]
    assert details["briefing"] == "Plain template"

    body = api.get(f"/api/datasets/{sid}/analysis").json()
    assert body["briefing"]["generated_by"] == "template"
    assert body["findings"][0]["id"] == "f0"
    assert any("Monthly" in f["title"] for f in body["findings"])
    assert len(body["dashboard"]["kpis"]) == 4
    # Starting again returns the stored result without new Claude calls.
    calls = len(fake_claude.calls)
    assert api.post(f"/api/datasets/{sid}/analysis").json()["state"] == "done"
    assert len(fake_claude.calls) == calls == 3


def test_cleaning_decision_invalidates_the_analysis(api, fake_claude):
    sid = _start(api, fake_claude)
    api.post(f"/api/datasets/{sid}/analysis")
    assert _wait(api, sid)["state"] == "done"
    api.patch(f"/api/datasets/{sid}/cleaning/remove_duplicates", json={"applied": False})
    assert api.get(f"/api/datasets/{sid}/analysis/status").json()["state"] == "idle"
    assert api.get(f"/api/datasets/{sid}/analysis").status_code == 404


def test_works_with_claude_unavailable(api, fake_claude):
    sid = api.post("/api/datasets/samples/hr_attrition").json()["session_id"]
    for _ in range(3):
        fake_claude.queue(fake_response(stop_reason="refusal"))
    api.post(f"/api/datasets/{sid}/analysis")
    assert _wait(api, sid)["state"] == "done"
    body = api.get(f"/api/datasets/{sid}/analysis").json()
    assert body["briefing"]["sections"]
    assert body["drivers"]["target"] == "Attrition"


def test_failure_is_reported_plainly(api, fake_claude, monkeypatch):
    sid = _start(api, fake_claude)

    def boom(*args, **kwargs):
        raise RuntimeError("internal detail that must not leak")

    monkeypatch.setattr(analysis_api, "run_analysis", boom)
    api.post(f"/api/datasets/{sid}/analysis")
    status = _wait(api, sid)
    assert status["state"] == "error"
    assert "internal detail" not in status["error"]
    assert status["error"].startswith("Something went wrong")


def test_unknown_session(api):
    assert api.post("/api/datasets/" + "0" * 32 + "/analysis").status_code == 404


def test_status_waits_for_the_run_to_mark_it_done(api):
    """Between saving the result and writing "done", the status must not lose its step details."""
    sid = api.post("/api/datasets/samples/saas_churn").json()["session_id"]
    details = {"profile": "12 columns"}
    analysis_api._running.add(sid)
    try:
        analysis_api._write_status(sid, "running", "briefing", details=details)
        sessions.save_json(sid, artefacts.ANALYSIS, {"saved": True})
        assert analysis_api.read_status(sid)["state"] == "running"
        analysis_api._write_status(sid, "done", details=details)
    finally:
        analysis_api._running.discard(sid)
    done = analysis_api.read_status(sid)
    assert done["state"] == "done"
    assert {s["name"]: s["detail"] for s in done["steps"]}["profile"] == "12 columns"
