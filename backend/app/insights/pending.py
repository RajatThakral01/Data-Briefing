"""What the unanswered cleaning questions would change.

Proposed fixes stay off until the user turns them on ("ask, don't assume"). The report is built without
them, so a skipped question can move the headline numbers: four typo'd quantities of 9999 can make revenue
look a third higher than it is. This module measures that, in code: each open fix applied on its own to
the cleaned data, then all of them together, and the main number recomputed each time. The report shows
the result above the KPI cards.
"""

from __future__ import annotations

import logging
import math

import pandas as pd

from app.insights.metrics import Metric, change, evaluate, show
from app.insights.models import PendingFix, PendingFixes
from app.pipeline.cleaning import CleaningPlan, Fix, apply_fix

logger = logging.getLogger(__name__)

# The headline warning shows when the open fixes would move the main number by at least this much (%);
# smaller effects get one quiet line.
NOTICEABLE_PCT = 1.0


def _open(plan: CleaningPlan | None) -> list[Fix]:
    return [f for f in plan.fixes if f.safety == "proposed" and not f.applied] if plan else []


def _value(df: pd.DataFrame, metric: Metric) -> float | None:
    try:
        value = evaluate(df, metric)
    except Exception:  # noqa: BLE001 - a fix that removes a column the number needs: no number to show
        return None
    return None if value is None or math.isnan(value) else value


def _size(new: float | None, old: float | None, metric: Metric) -> tuple[float | None, str | None]:
    """The change as a comparable percent (for the threshold) and as display text."""
    if new is None or old is None:
        return None, None
    size, display, _ = change(new, old, metric)
    if math.isnan(size):
        return None, None
    if metric.format in ("rate", "percent"):  # points: compare relative to the old value
        pct = abs(new / old - 1) * 100 if old else (0.0 if new == old else 100.0)
    else:
        pct = abs(size)
    return pct, display


def measure(df: pd.DataFrame, plan: CleaningPlan | None, main: Metric) -> PendingFixes | None:
    """``df`` is the cleaned data the report was built on (applied fixes only)."""
    fixes = _open(plan)
    if not fixes:
        return None
    now = _value(df, main)
    items: list[PendingFix] = []
    together = df
    for fix in fixes:
        try:
            alone = apply_fix(df, fix)
            together = apply_fix(together, fix)
        except Exception:  # noqa: BLE001 - never let the warning break the report
            logger.warning("Couldn't measure fix %s", fix.id, exc_info=True)
            items.append(PendingFix(fix_id=fix.id, kind=fix.kind.value, question=fix.question))
            continue
        pct, display = _size(_value(alone, main), now, main)
        items.append(
            PendingFix(
                fix_id=fix.id,
                kind=fix.kind.value,
                question=fix.question,
                change=display if pct else None,
                change_pct=round(pct, 2) if pct else 0.0,
                rows_change=len(alone) - len(df),
            )
        )
    with_all = _value(together, main)
    pct, display = _size(with_all, now, main)
    return PendingFixes(
        metric=main.title,
        now=show(now, main) if now is not None else None,
        with_fixes=show(with_all, main) if with_all is not None else None,
        change=display if pct else None,
        change_pct=round(pct, 2) if pct else 0.0,
        rows_now=len(df),
        rows_with_fixes=len(together),
        noticeable=bool(pct and pct >= NOTICEABLE_PCT),
        fixes=items,
    )
