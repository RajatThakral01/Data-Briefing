"""Smart cleaning endpoints: build the plan, accept or undo fixes, export."""

from __future__ import annotations

import io
from pathlib import PurePath
from typing import Any

from fastapi import APIRouter, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict

from app.core import sessions
from app.errors import AppError
from app.pipeline import artefacts
from app.pipeline.cleaning import CleaningPlan, change_log, set_applied
from app.pipeline.store import ensure_clean_frame, ensure_cleaning, ensure_profile, load_plan, save_plan
from app.privacy.masking import mask_frame

router = APIRouter(tags=["cleaning"])


class FixDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    applied: bool


def _response(plan: CleaningPlan, rows_after: int) -> dict[str, Any]:
    return {
        **plan.model_dump(mode="json"),
        "rows_after": rows_after,
        "hidden_columns": plan.hidden_columns,
        "applied_count": sum(f.applied for f in plan.fixes),
        "open_questions": sum(f.safety == "proposed" and not f.applied for f in plan.fixes),
    }


def _rows_after(session_id: str) -> int:
    return len(sessions.load_frame(session_id, artefacts.CLEAN_FRAME))


@router.post("/datasets/{session_id}/cleaning")
def create_cleaning(session_id: str) -> dict[str, Any]:
    plan = ensure_cleaning(session_id)
    return _response(plan, _rows_after(session_id))


@router.get("/datasets/{session_id}/cleaning")
def get_cleaning(session_id: str) -> dict[str, Any]:
    plan = load_plan(session_id)
    if plan is None:
        raise AppError("not_ready", "We haven't cleaned this file yet.", 404)
    plan = ensure_cleaning(session_id)  # rebuilds the cleaned data if it was invalidated
    return _response(plan, _rows_after(session_id))


@router.patch("/datasets/{session_id}/cleaning/{fix_id:path}")
def decide_fix(session_id: str, fix_id: str, decision: FixDecision) -> dict[str, Any]:
    with sessions.lock(session_id):
        plan = load_plan(session_id)
        if plan is None:
            raise AppError("not_ready", "We haven't cleaned this file yet.", 404)
        updated = set_applied(plan, fix_id, decision.applied)
        artefacts.invalidate_after(session_id, artefacts.CLEANING)
        clean = save_plan(session_id, updated)
        return _response(updated, len(clean))


def _export_name(session_id: str, suffix: str) -> str:
    stem = PurePath(sessions.get_meta(session_id)["filename"]).stem or "data"
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in stem)[:60]
    return f"{safe}-{suffix}"


@router.get("/datasets/{session_id}/export/cleaned.csv")
def export_cleaned(session_id: str, unmasked: bool = Query(False)) -> Response:
    """The cleaned data as CSV. Private columns are masked unless asked otherwise."""
    df = ensure_clean_frame(session_id)
    if not unmasked:
        df = mask_frame(df, ensure_profile(session_id))
    buffer = io.StringIO()
    df.to_csv(buffer, index=False, date_format="%Y-%m-%d")
    name = _export_name(session_id, "cleaned.csv")
    return Response(
        content=buffer.getvalue().encode("utf-8-sig"),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/datasets/{session_id}/export/changes.txt")
def export_changes(session_id: str) -> Response:
    plan = ensure_cleaning(session_id)
    text = change_log(plan, sessions.get_meta(session_id)["filename"])
    name = _export_name(session_id, "changes.txt")
    return Response(
        content=text.encode("utf-8"),
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
