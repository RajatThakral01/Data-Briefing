"""Column Intelligence endpoints: build, read and correct a dataset's profile."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict

from app.core import sessions
from app.core.jsonsafe import to_jsonable
from app.errors import AppError
from app.pipeline import artefacts
from app.pipeline.column_intelligence import apply_edit, rule_profile
from app.pipeline.models import Aggregation, Role, SemanticType, Sensitivity
from app.pipeline.profiler import profile_frame
from app.pipeline.store import ensure_profile, load_profile
from app.privacy.masking import mask_frame

router = APIRouter(tags=["column intelligence"])


class ColumnEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str | None = None
    description: str | None = None
    semantic_type: SemanticType | None = None
    role: Role | None = None
    sensitivity: Sensitivity | None = None
    aggregation: Aggregation | None = None
    is_main_metric: bool | None = None


@router.post("/datasets/{session_id}/profile")
def create_profile(session_id: str) -> dict[str, Any]:
    return ensure_profile(session_id).model_dump(mode="json")


@router.get("/datasets/{session_id}/profile")
def get_profile(session_id: str) -> dict[str, Any]:
    profile = load_profile(session_id)
    if profile is None:
        raise AppError("not_ready", "We haven't looked at this file's columns yet.", 404)
    return profile.model_dump(mode="json")


@router.patch("/datasets/{session_id}/columns/{column_name}")
def edit_column(session_id: str, column_name: str, edit: ColumnEdit) -> dict[str, Any]:
    with sessions.lock(session_id):
        profile = load_profile(session_id)
        if profile is None:
            raise AppError("not_ready", "We haven't looked at this file's columns yet.", 404)
        changes = edit.model_dump(exclude_none=True, mode="json")
        if not changes:
            return profile.model_dump(mode="json")
        updated = apply_edit(profile, column_name, changes)
        sessions.save_json(session_id, artefacts.PROFILE, updated.model_dump(mode="json"))
        artefacts.invalidate_after(session_id, artefacts.PROFILE)
        return updated.model_dump(mode="json")


@router.get("/datasets/{session_id}/preview")
def preview(session_id: str, limit: int = Query(20, ge=1, le=100)) -> dict[str, Any]:
    """First rows of the data with private columns masked."""
    name = artefacts.CLEAN_FRAME if sessions.has_frame(session_id, artefacts.CLEAN_FRAME) else "raw"
    df = sessions.load_frame(session_id, name)
    profile = load_profile(session_id)
    if profile is None:
        # No AI call just to preview: code rules are enough to find private columns.
        profile = rule_profile(profile_frame(df), sessions.get_meta(session_id)["filename"])
    rows = mask_frame(df.head(limit), profile)
    return {
        "columns": list(rows.columns),
        "rows": to_jsonable(rows.astype(object).where(rows.notna(), None).to_dict(orient="records")),
        "masked_columns": [c.name for c in profile.columns if c.sensitivity.is_private],
        "source": "cleaned" if name == artefacts.CLEAN_FRAME else "original",
    }
