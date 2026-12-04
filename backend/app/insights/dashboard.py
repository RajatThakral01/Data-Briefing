"""The default dashboard: KPI tiles, the main metric over time and by its most
telling groups, then the charts of the top findings."""

from __future__ import annotations

import pandas as pd

from app.insights import charts
from app.insights.detectors import Timeline
from app.insights.metrics import by_group, evaluate
from app.insights.models import ChartSpec, Dashboard, Finding
from app.insights.playbooks import Setup

MAX_CHARTS = 8


def build_dashboard(
    df: pd.DataFrame, setup: Setup, tl: Timeline | None, kpis: list[ChartSpec], findings: list[Finding]
) -> Dashboard:
    main = setup.main
    out: list[ChartSpec] = []
    if tl:
        series = tl.full(df, main)
        if len(series) >= 3:
            out.append(charts.line(f"{main.title} by {tl.grain}", main, series, tl.grain))

    # Groups that findings point at come first.
    mentioned = [f.dimension for f in findings if f.dimension]
    names = list(dict.fromkeys([*mentioned, *[d.name for d in setup.dimensions]]))
    dims = [d for name in names for d in setup.dimensions if d.name == name][:2]
    for dim in dims:
        groups = by_group(df, main, dim.name)
        if len(groups) >= 2:
            reference = None if main.additive else evaluate(df, main)
            out.append(
                charts.bar(
                    f"{main.title} by {dim.label.lower()}",
                    main,
                    groups,
                    dim.name,
                    dimension_label=dim.label,
                    reference=reference,
                )
            )

    titles = {c.title for c in out}
    for finding in findings:
        if len(out) >= MAX_CHARTS:
            break
        chart = finding.chart
        if chart is None or chart.title in titles:
            continue
        titles.add(chart.title)
        out.append(chart)
    return Dashboard(kpis=kpis, charts=out)
