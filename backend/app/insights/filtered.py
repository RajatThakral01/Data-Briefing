"""The dashboard recomputed for a slice of the data (the page's global filters).

The metrics and groupings come from the whole file, so a filter never changes
what is measured, only which rows count. Charts: the main metric over time,
then by each grouping that still has more than one value, then the first
outcome (churn, returns...) by the first grouping. Groups under ten rows are
dropped as everywhere else.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from app.insights import charts
from app.insights import detectors as d
from app.insights.metrics import MIN_GROUP_ROWS, by_group, evaluate
from app.insights.models import ChartSpec
from app.insights.playbooks import Setup, build_setup
from app.pipeline.cleaning import CleaningPlan
from app.pipeline.models import DatasetProfile

MAX_FILTER_COLUMNS = 3
MAX_FILTER_VALUES = 30
MAX_CHARTS = 6


def filter_columns(setup: Setup) -> list:
    return [c for c in setup.dimensions if not c.sensitivity.is_private][:MAX_FILTER_COLUMNS]


def filter_options(df: pd.DataFrame, profile: DatasetProfile, plan: CleaningPlan | None) -> dict[str, Any]:
    setup = build_setup(df, profile, plan)
    columns = []
    for column in filter_columns(setup):
        counts = df[column.name].dropna().astype(str).value_counts()
        columns.append(
            {
                "name": column.name,
                "label": column.label,
                "values": list(counts.index[:MAX_FILTER_VALUES]),
                "more": len(counts) > MAX_FILTER_VALUES,
            }
        )
    time = None
    if setup.time:
        times = pd.to_datetime(df[setup.time], errors="coerce").dropna()
        if len(times):
            time = {
                "column": setup.time,
                "label": next((c.label for c in setup.profile.columns if c.name == setup.time), setup.time),
                "start": f"{times.min():%Y-%m-%d}",
                "end": f"{times.max():%Y-%m-%d}",
            }
    return {"columns": columns, "time": time}


def apply_filters(
    df: pd.DataFrame,
    setup: Setup,
    filters: dict[str, list[str]],
    start: str | None,
    end: str | None,
) -> pd.DataFrame:
    allowed = {c.name for c in filter_columns(setup)}
    mask = pd.Series(True, index=df.index)
    for name, values in filters.items():
        if name in allowed and values:
            mask &= df[name].astype(str).isin([str(v) for v in values])
    if setup.time and (start or end):
        times = pd.to_datetime(df[setup.time], errors="coerce")
        if start:
            mask &= times >= pd.Timestamp(start)
        if end:
            mask &= times <= pd.Timestamp(end) + pd.Timedelta(days=1) - pd.Timedelta(microseconds=1)
    return df[mask]


def filtered_dashboard(
    df: pd.DataFrame,
    profile: DatasetProfile,
    plan: CleaningPlan | None,
    filters: dict[str, list[str]],
    start: str | None = None,
    end: str | None = None,
) -> dict[str, Any]:
    setup = build_setup(df, profile, plan)
    part = apply_filters(df, setup, filters, start, end)
    result: dict[str, Any] = {
        "rows": len(part),
        "total_rows": len(df),
        "kpis": [],
        "charts": [],
        "message": None,
    }
    if len(part) < MIN_GROUP_ROWS:
        result["message"] = (
            f"Only {len(part)} {setup.singular if len(part) == 1 else setup.plural} match these filters: "
            f"too few to chart. Try widening them."
        )
        return result

    tl = d.timeline(part, setup)
    _, tiles = d.kpi_summary(part, setup, tl)
    out: list[ChartSpec] = []
    main = setup.main
    if tl:
        series = tl.full(part, main)
        if len(series) >= 3:
            out.append(charts.line(f"{main.title} by {tl.grain}", main, series, tl.grain))
    groupings = [c for c in setup.dimensions if part[c.name].nunique(dropna=True) > 1]
    for column in groupings:
        if len(out) >= MAX_CHARTS - 1:
            break
        groups = by_group(part, main, column.name)
        if len(groups) >= 2:
            reference = None if main.additive else evaluate(part, main)
            out.append(
                charts.bar(
                    f"{main.title} by {column.label.lower()}",
                    main,
                    groups,
                    column.name,
                    dimension_label=column.label,
                    reference=reference,
                )
            )
    outcome = next((m for m in setup.outcomes if m.key != main.key), None)
    if outcome and groupings:
        groups = by_group(part, outcome, groupings[0].name)
        if len(groups) >= 2:
            out.append(
                charts.bar(
                    f"{outcome.title} by {groupings[0].label.lower()}",
                    outcome,
                    groups,
                    groupings[0].name,
                    dimension_label=groupings[0].label,
                    reference=evaluate(part, outcome),
                )
            )
    result["kpis"] = [t.model_dump(mode="json") for t in tiles]
    result["charts"] = [c.model_dump(mode="json") for c in out[:MAX_CHARTS]]
    return result
