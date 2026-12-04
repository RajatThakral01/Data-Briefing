"""The pipeline's stored steps: each is built once per session, saved, and reused.

profile → cleaning plan → cleaned data. Route handlers and the analysis job both call these, so they live
here rather than in any one route file. Each read-change-save runs under the session's lock.
"""

from __future__ import annotations

import pandas as pd

from app.core import sessions
from app.pipeline import artefacts
from app.pipeline.cleaning import CleaningPlan, build_plan, replay, set_applied
from app.pipeline.column_intelligence import build_profile
from app.pipeline.models import DatasetProfile


def load_profile(session_id: str) -> DatasetProfile | None:
    raw = sessions.load_json(session_id, artefacts.PROFILE)
    return DatasetProfile.model_validate(raw) if raw else None


def ensure_profile(session_id: str) -> DatasetProfile:
    """Return the stored profile, building it (one Claude call) if needed."""
    with sessions.lock(session_id):  # concurrent first requests make one Claude call, not several
        profile = load_profile(session_id)
        if profile is None:
            meta = sessions.get_meta(session_id)
            df = sessions.load_frame(session_id)
            profile = build_profile(df, filename=meta["filename"], session_id=session_id)
            sessions.save_json(session_id, artefacts.PROFILE, profile.model_dump(mode="json"))
        return profile


def load_plan(session_id: str) -> CleaningPlan | None:
    raw = sessions.load_json(session_id, artefacts.CLEANING)
    return CleaningPlan.model_validate(raw) if raw else None


def save_plan(session_id: str, plan: CleaningPlan) -> pd.DataFrame:
    clean = replay(sessions.load_frame(session_id), plan)
    sessions.save_json(session_id, artefacts.CLEANING, plan.model_dump(mode="json"))
    sessions.save_frame(session_id, artefacts.CLEAN_FRAME, clean)
    return clean


def _restore_decisions(session_id: str, plan: CleaningPlan) -> CleaningPlan:
    """Re-apply the user's own decisions from before a column edit, for fixes that still exist."""
    kept = sessions.load_json(session_id, artefacts.KEPT_DECISIONS) or {}
    for fix_id, applied in kept.items():
        if plan.fix(fix_id) is not None:
            plan = set_applied(plan, fix_id, applied)
    if kept:
        sessions.delete_json(session_id, artefacts.KEPT_DECISIONS)
    return plan


def ensure_cleaning(session_id: str) -> CleaningPlan:
    """Return the stored plan, building it (and the cleaned data) if needed."""
    with sessions.lock(session_id):
        plan = load_plan(session_id)
        if plan is None:
            profile = ensure_profile(session_id)
            plan = build_plan(sessions.load_frame(session_id), profile, session_id=session_id)
            plan = _restore_decisions(session_id, plan)
            save_plan(session_id, plan)
        elif not sessions.has_frame(session_id, artefacts.CLEAN_FRAME):
            save_plan(session_id, plan)
        return plan


def ensure_clean_frame(session_id: str) -> pd.DataFrame:
    ensure_cleaning(session_id)
    return sessions.load_frame(session_id, artefacts.CLEAN_FRAME)
