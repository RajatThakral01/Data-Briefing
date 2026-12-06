"""The analysis job (profile → cleaning → patterns → drivers → briefing) and its API.

The job runs in a small thread pool. Its progress is stored in the session, so
a page refresh or a second tab sees the same state, and streamed to the
browser as Server-Sent Events.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import threading
import time
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, StreamingResponse

from app.core import limits, sessions
from app.errors import AppError
from app.insights.engine import run_analysis
from app.insights.models import Analysis
from app.pipeline import artefacts
from app.pipeline.cleaning import CleaningPlan
from app.pipeline.models import DatasetProfile
from app.pipeline.store import ensure_clean_frame, ensure_cleaning, ensure_profile

logger = logging.getLogger(__name__)
router = APIRouter(tags=["analysis"])

STATUS = "analysis_status"
STEPS = [
    ("profile", "Understanding your columns"),
    ("cleaning", "Cleaning your data"),
    ("patterns", "Looking for patterns"),
    ("drivers", "Finding what drives the results"),
    ("briefing", "Writing your briefing"),
]
_STEP_NAMES = [name for name, _ in STEPS]
STREAM_TIMEOUT_SECONDS = 180
_POLL_SECONDS = 0.3

_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="analysis")
_lock = threading.Lock()
_running: set[str] = set()


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _write_status(
    session_id: str,
    state: str,
    step: str | None = None,
    error: str | None = None,
    details: dict[str, str] | None = None,
) -> dict:
    details = details or {}
    status = {
        "state": state,  # idle | running | done | error
        "step": step,
        "steps": [
            {
                "name": name,
                "label": label,
                "done": state == "done"
                or (step in _STEP_NAMES and _STEP_NAMES.index(name) < _STEP_NAMES.index(step)),
                "detail": details.get(name),
            }
            for name, label in STEPS
        ],
        "error": error,
        "updated_at": _now(),
    }
    sessions.save_json(session_id, STATUS, status)
    return status


def read_status(session_id: str) -> dict:
    status = sessions.load_json(session_id, STATUS)
    has_result = sessions.load_json(session_id, artefacts.ANALYSIS) is not None
    if has_result:
        if status and status["state"] == "done":
            return status
        if status and session_id in _running:
            return status  # saved a moment ago: the run is about to mark it done, with its step details
        return _write_status(session_id, "done")
    if status is None or status["state"] == "done":  # never run, or invalidated since
        return {"state": "idle", "step": None, "steps": [], "error": None}
    if status["state"] == "running" and session_id not in _running:
        # The server restarted mid-run: report it so the page can start again.
        return _write_status(session_id, "error", error="The analysis was interrupted. Please run it again.")
    return status


def _inputs_fingerprint(session_id: str) -> str:
    """Changes when the user edits a column or a cleaning decision during the run."""
    parts = [
        sessions.load_json(session_id, artefacts.PROFILE),
        sessions.load_json(session_id, artefacts.CLEANING),
    ]
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


def _profile_detail(profile: DatasetProfile) -> str:
    total = len(profile.columns)
    private = sum(1 for c in profile.columns if c.sensitivity.is_private)
    text = f"{total} column{'s' if total != 1 else ''}"
    return f"{text}, {private} private" if private else text


def _cleaning_detail(plan: CleaningPlan) -> str:
    done = sum(1 for f in plan.fixes if f.applied)
    asks = sum(1 for f in plan.fixes if f.safety == "proposed" and not f.applied)
    if not done and not asks:
        return "Already clean"
    parts = [f"{done} fix{'es' if done != 1 else ''}"] if done else []
    if asks:
        parts.append(f"{asks} to check")
    return ", ".join(parts)


def _run(session_id: str) -> None:
    try:
        for _attempt in range(2):
            details: dict[str, str] = {}
            _write_status(session_id, "running", "profile")
            profile = ensure_profile(session_id)
            details["profile"] = _profile_detail(profile)
            _write_status(session_id, "running", "cleaning", details=details)
            plan = ensure_cleaning(session_id)
            details["cleaning"] = _cleaning_detail(plan)
            fingerprint = _inputs_fingerprint(session_id)
            df = ensure_clean_frame(session_id)
            analysis = run_analysis(
                df,
                profile,
                plan,
                session_id=session_id,
                progress=lambda step, d=details: _write_status(session_id, "running", step, details=d),
                note=lambda step, text, d=details: d.__setitem__(step, text),
            )
            if _inputs_fingerprint(session_id) == fingerprint:
                sessions.save_json(session_id, artefacts.ANALYSIS, analysis.model_dump(mode="json"))
                _write_status(session_id, "done", details=details)
                return
            logger.info("Inputs changed during the analysis of %s; running again", session_id)
        _write_status(
            session_id, "error", error="Your changes came in while we were working. Please run it again."
        )
    except AppError as exc:
        _write_status(session_id, "error", error=exc.message)
    except Exception:  # noqa: BLE001
        logger.exception("Analysis failed for %s", session_id)
        _write_status(
            session_id, "error", error="Something went wrong while analysing this file. Please try again."
        )
    finally:
        with _lock:
            _running.discard(session_id)


def start_analysis(session_id: str, request: Request | None = None) -> dict:
    """Start the analysis unless it is running or done. Only a run that starts counts toward the
    visitor's daily limit."""
    sessions.get_meta(session_id)  # 404 if the session is gone
    with _lock:
        if session_id in _running:
            return read_status(session_id)
        if sessions.load_json(session_id, artefacts.ANALYSIS) is not None:
            return read_status(session_id)
        if request is not None:
            limits.check_and_count(request, "analyses")
        _running.add(session_id)
        status = _write_status(session_id, "running", "profile")
    _executor.submit(_run, session_id)
    return status


@router.post("/datasets/{session_id}/analysis", status_code=202)
def create_analysis(session_id: str, request: Request) -> dict[str, Any]:
    return start_analysis(session_id, request)


@router.get("/datasets/{session_id}/analysis/status")
def get_status(session_id: str) -> dict[str, Any]:
    return read_status(session_id)


@router.get("/datasets/{session_id}/analysis")
def get_analysis(session_id: str) -> Any:
    raw = sessions.load_json(session_id, artefacts.ANALYSIS)
    if raw is not None:
        return Analysis.model_validate(raw).model_dump(mode="json")
    status = read_status(session_id)
    if status["state"] == "running":
        return JSONResponse(
            status_code=409, content={"error": {"code": "running", "message": "Still working on it."}}
        )
    raise AppError("not_ready", "This file hasn't been analysed yet.", 404)


def _event(name: str, data: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(data)}\n\n"


async def _stream(session_id: str) -> AsyncIterator[str]:
    """Async, so a waiting stream holds no worker thread (sync routes share one small thread pool)."""
    deadline = time.monotonic() + STREAM_TIMEOUT_SECONDS
    last_sent = None
    last_beat = time.monotonic()
    while time.monotonic() < deadline:
        try:
            status = await run_in_threadpool(read_status, session_id)
        except AppError as exc:
            yield _event("error", {"state": "error", "error": exc.message})
            return
        if status != last_sent:
            last_sent = status
            name = {"done": "done", "error": "error"}.get(status["state"], "progress")
            yield _event(name, status)
            if status["state"] in ("done", "error", "idle"):
                return
        if time.monotonic() - last_beat > 15:
            last_beat = time.monotonic()
            yield ": keep-alive\n\n"
        await asyncio.sleep(_POLL_SECONDS)
    yield _event("error", {"state": "error", "error": "This is taking longer than expected. Please refresh."})


@router.get("/datasets/{session_id}/analysis/events")
def analysis_events(session_id: str) -> StreamingResponse:
    sessions.get_meta(session_id)
    return StreamingResponse(
        _stream(session_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
