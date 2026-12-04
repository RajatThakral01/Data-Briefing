"""Chart specs chosen from roles: time → line, groups → bar, KPI → tile."""

from __future__ import annotations

import math
from typing import Any

import pandas as pd

from app.insights.metrics import Metric
from app.insights.models import ChartSpec

MAX_BARS = 12


def _num(value: Any) -> float | None:
    if value is None:
        return None
    value = float(value)
    return None if math.isnan(value) or math.isinf(value) else round(value, 6)


def period_label(ts: pd.Timestamp, grain: str) -> str:
    if grain == "month":
        return ts.strftime("%b %Y")
    return ts.strftime("%d %b %Y")


def line(title: str, metric: Metric, series: pd.DataFrame, grain: str, *, highlight: list[str] | None = None):
    data = [
        {
            "x": row.period.strftime("%Y-%m-%d"),
            "label": period_label(row.period, grain),
            "value": _num(row.value),
        }
        for row in series.itertuples()
    ]
    return ChartSpec(
        type="line",
        title=title,
        x="x",
        y="value",
        x_label={"month": "Month", "week": "Week", "day": "Day"}[grain],
        y_label=metric.label,
        y_format=metric.format,
        unit=metric.unit,
        data=data,
        highlight=highlight or [],
    )


def bar(
    title: str,
    metric: Metric,
    groups: pd.DataFrame,
    key: str,
    *,
    dimension_label: str,
    highlight: list[str] | None = None,
    reference: float | None = None,
) -> ChartSpec:
    rows = groups.head(MAX_BARS)
    data = [{"x": str(r[key]), "value": _num(r["value"]), "rows": int(r["rows"])} for _, r in rows.iterrows()]
    return ChartSpec(
        type="bar",
        title=title,
        x="x",
        y="value",
        x_label=dimension_label,
        y_label=metric.label,
        y_format=metric.format,
        unit=metric.unit,
        data=data,
        highlight=highlight or [],
        reference={"value": _num(reference), "label": "Overall"} if reference is not None else None,
        horizontal=len(data) > 6 or any(len(d["x"]) > 14 for d in data),
    )


def kpi(
    metric: Metric,
    value: float,
    display: str,
    *,
    change: str | None,
    spark: pd.DataFrame | None,
    delta: dict[str, Any] | None = None,
) -> ChartSpec:
    """``delta`` = {direction: up|down|flat, size: "12.3%", latest: "Nov 2025", compared_with: "Nov 2024",
    good: True|False|None} so the page can colour the change without parsing words."""
    data = []
    if spark is not None:
        data = [{"x": r.period.strftime("%Y-%m-%d"), "value": _num(r.value)} for r in spark.itertuples()]
    return ChartSpec(
        type="kpi",
        title=metric.title,
        y_format=metric.format,
        unit=metric.unit,
        data=data,
        reference={"value": _num(value), "display": display, "change": change, "delta": delta},
    )
