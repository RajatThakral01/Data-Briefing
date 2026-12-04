"""AI usage and audit log for the Settings panel.

Both are per session only: the audit log holds every visitor's session ids, and a session id is the only key
to that visitor's data, so the log is never listed across sessions.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request

from app.ai import audit
from app.config import settings
from app.core import limits, sessions

router = APIRouter(tags=["usage"])


@router.get("/usage")
def usage(session_id: str) -> dict[str, Any]:
    sessions.get_meta(session_id)  # 404 unless the session exists
    return audit.usage_summary(session_id)


@router.get("/audit")
def audit_log(
    session_id: str,
    failures_only: bool = False,
    limit: int = Query(100, ge=1, le=1000),
) -> list[dict[str, Any]]:
    sessions.get_meta(session_id)
    return audit.list_calls(session_id, failures_only=failures_only, limit=limit)


@router.get("/limits")
def demo_limits(request: Request) -> dict[str, Any]:
    """What this visitor has left today, and whether AI is available right now."""
    return {
        "model": settings.claude_model,
        "remaining": limits.remaining(request),
        "per_day": {kind: getattr(settings, attr) or None for kind, (attr, _) in limits.KINDS.items()},
        "ai_available": limits.ai_available(),
    }
