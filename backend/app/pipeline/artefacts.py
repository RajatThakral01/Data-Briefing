"""Names of the files each pipeline step stores in a session, and invalidation.

When an earlier step's output changes (a user edits a column, or undoes a
cleaning fix), everything computed from it is deleted so it is rebuilt.
"""

from __future__ import annotations

from app.core import sessions

PROFILE = "profile"  # JSON: DatasetProfile
CLEANING = "cleaning"  # JSON: cleaning plan and decisions
CLEAN_FRAME = "clean"  # Parquet: cleaned data
ANALYSIS = "analysis"  # JSON: findings, drivers, dashboard specs, briefing
# JSON: the user's own fix decisions ({fix id: applied}), kept while a profile edit rebuilds the plan.
KEPT_DECISIONS = "kept_decisions"

# Step -> artefacts that depend on it, in pipeline order.
_DOWNSTREAM = {
    PROFILE: [CLEANING, CLEAN_FRAME, ANALYSIS],
    CLEANING: [CLEAN_FRAME, ANALYSIS],
    ANALYSIS: [],
}
_FRAMES = {CLEAN_FRAME}


def invalidate_after(session_id: str, step: str) -> None:
    if step == PROFILE:
        _keep_user_decisions(session_id)
    for name in _DOWNSTREAM.get(step, []):
        if name in _FRAMES:
            sessions.delete_frame(session_id, name)
        else:
            sessions.delete_json(session_id, name)


def _keep_user_decisions(session_id: str) -> None:
    """A column edit rebuilds the cleaning plan. Remember the fixes the user switched themselves (an accepted
    merge, an undone fix), so the rebuilt plan can carry them over instead of quietly resetting them."""
    plan = sessions.load_json(session_id, CLEANING)
    if not plan:
        return
    kept = sessions.load_json(session_id, KEPT_DECISIONS) or {}
    for fix in plan.get("fixes", []):
        if fix["applied"] != (fix["safety"] == "auto"):  # differs from the default: the user's choice
            kept[fix["id"]] = fix["applied"]
    sessions.save_json(session_id, KEPT_DECISIONS, kept)
