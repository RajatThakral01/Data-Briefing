"""Dashboard filters: the options, and the dashboard recomputed for a slice of the rows."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core import sessions
from app.insights.filtered import filter_options, filtered_dashboard
from app.pipeline.store import ensure_clean_frame, ensure_profile, load_plan

router = APIRouter(tags=["dashboard"])


class DashboardFilters(BaseModel):
    filters: dict[str, list[str]] = Field(default_factory=dict, max_length=10)
    start: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    end: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


@router.get("/datasets/{session_id}/dashboard/filters")
def get_filter_options(session_id: str) -> dict[str, Any]:
    sessions.get_meta(session_id)
    profile = ensure_profile(session_id)
    return filter_options(ensure_clean_frame(session_id), profile, load_plan(session_id))


@router.post("/datasets/{session_id}/dashboard")
def get_filtered_dashboard(session_id: str, body: DashboardFilters) -> dict[str, Any]:
    sessions.get_meta(session_id)
    profile = ensure_profile(session_id)
    return filtered_dashboard(
        ensure_clean_frame(session_id), profile, load_plan(session_id), body.filters, body.start, body.end
    )
