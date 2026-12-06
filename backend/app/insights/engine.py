"""Run the whole insights engine on cleaned data."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

import pandas as pd

from app.insights import detectors as d
from app.insights.briefing import write_briefing
from app.insights.dashboard import build_dashboard
from app.insights.drivers import analyse_drivers
from app.insights.models import Analysis, Finding, Period
from app.insights.pending import measure as measure_pending
from app.insights.playbooks import build_setup
from app.insights.ranking import number, rank
from app.pipeline.cleaning import CleaningPlan
from app.pipeline.models import DatasetProfile

logger = logging.getLogger(__name__)

Progress = Callable[[str], None]
Note = Callable[[str, str], None]


def _safe(name: str, check: Callable[[], list[Finding]]) -> list[Finding]:
    """One failing check must not sink the whole analysis."""
    try:
        return check()
    except Exception:  # noqa: BLE001
        logger.exception("Pattern check %s failed", name)
        return []


def run_analysis(
    df: pd.DataFrame,
    profile: DatasetProfile,
    plan: CleaningPlan | None = None,
    *,
    session_id: str | None = None,
    progress: Progress | None = None,
    note: Note | None = None,
) -> Analysis:
    timings: dict[str, float] = {}
    started = time.perf_counter()

    def step(name: str) -> None:
        if progress:
            progress(name)

    def tell(name: str, text: str) -> None:
        """A short fact about a finished step, shown on the progress page."""
        if note:
            note(name, text)

    step("patterns")
    setup = build_setup(df, profile, plan)
    tl = d.timeline(df, setup)
    kpi_finding, tiles = d.kpi_summary(df, setup, tl)
    findings: list[Finding] = []
    # Seasonality first: it marks the peak months the other time checks then ignore.
    findings += _safe("seasonality", lambda: d.seasonality(df, setup, tl))
    findings += _safe("period_change", lambda: d.period_change(df, setup, tl))
    findings += _safe("trend", lambda: d.trend(df, setup, tl))
    findings += _safe("anomalies", lambda: d.anomalies(df, setup, tl))
    findings += _safe("segment_gaps", lambda: d.segment_gaps(df, setup))
    findings += _safe("concentration", lambda: d.concentration(df, setup))
    findings += _safe("mix_shift", lambda: d.mix_shift(df, setup, tl))
    findings += _safe("risk_groups", lambda: d.risk_groups(df, setup))
    timings["patterns"] = round(time.perf_counter() - started, 3)
    tell("patterns", f"{len(findings)} pattern{'s' if len(findings) != 1 else ''} found")

    step("drivers")
    t = time.perf_counter()
    drivers = None
    try:
        drivers, driver_findings = analyse_drivers(df, setup)
        findings += driver_findings
    except Exception:  # noqa: BLE001
        logger.exception("Driver analysis failed")
    timings["drivers"] = round(time.perf_counter() - t, 3)
    if drivers and drivers.drivers:
        tell("drivers", f"Top driver: {drivers.drivers[0].label}")
    else:
        tell("drivers", "No strong drivers")

    ranked = rank(findings)
    kpis = number([kpi_finding], start=0)[0]
    dashboard = build_dashboard(df, setup, tl, tiles, ranked)

    step("briefing")
    t = time.perf_counter()
    briefing = write_briefing(setup, kpis, ranked, len(df), session_id=session_id)
    timings["briefing"] = round(time.perf_counter() - t, 3)
    tell("briefing", "Written by Claude" if briefing.generated_by == "ai" else "Plain template")
    try:
        pending = measure_pending(df, plan, setup.main)
    except Exception:  # noqa: BLE001 - the warning is extra; never lose the report over it
        logger.exception("Measuring the open fixes failed")
        pending = None
    timings["total"] = round(time.perf_counter() - started, 3)

    period = None
    if tl:
        period = Period(
            column=tl.column,
            start=tl.start.strftime("%Y-%m-%d"),
            end=tl.end.strftime("%Y-%m-%d"),
            grain=tl.grain,
        )
    return Analysis(
        title=profile.title,
        domain=profile.domain.value,
        row_count=len(df),
        period=period,
        findings=[kpis, *ranked],
        drivers=drivers,
        dashboard=dashboard,
        briefing=briefing,
        timings=timings,
        pending_fixes=pending,
    )
