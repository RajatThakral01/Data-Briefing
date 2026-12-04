"""Pattern checks. Each detector returns candidate findings with facts and a chart.

All numbers are computed here; titles are complete sentences written by code
so the product works without the AI, and the briefing writer only rephrases.
"""

from __future__ import annotations

import calendar
import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy import stats

from app.insights import charts
from app.insights.metrics import (
    MIN_GROUP_ROWS,
    Metric,
    by_group,
    by_period,
    change,
    evaluate,
    format_value,
    parts,
    relative_gap,
    show,
    value_from,
    yes_mask,
)
from app.insights.models import ChartSpec, Fact, Finding, FindingKind
from app.insights.playbooks import Setup
from app.pipeline.models import ColumnProfile, SemanticType

# Thresholds, in one place.
P_VALUE = 0.01
MIN_GAP = 0.20  # relative gap between a group and the rest
MIN_RATE_POINTS = 2.0
MIN_PERIOD_CHANGE = 10.0  # percent
MIN_TREND = 15.0  # percent over the period
RISK_MIN_ROWS = 30
RISK_LIFT = 1.5


# ── Helpers ──────────────────────────────────────────────────────────────────


class Facts:
    def __init__(self) -> None:
        self.items: dict[str, Fact] = {}

    def add(self, name: str, value: float | None, display: str, fmt: str = "number", label: str = "") -> str:
        clean = (
            None if value is None or (isinstance(value, float) and not math.isfinite(value)) else float(value)
        )
        self.items[name] = Fact(id=name, value=clean, display=display, format=fmt, label=label)
        return display

    def metric(self, name: str, value: float, metric: Metric, label: str = "") -> str:
        return self.add(name, value, show(value, metric), metric.format, label or metric.label)

    def text(self, name: str, text: str, label: str = "") -> str:
        return self.add(name, None, text, "text", label)


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def metric_weight(setup: Setup, metric: Metric | None) -> float:
    if metric is None or metric.is_main:
        return 1.0
    return 0.8 if metric in setup.kpis else 0.55


def impact(
    setup: Setup, kind: FindingKind, metric: Metric | None, effect: float, coverage: float, *, medium=False
):
    effect = max(min(effect, 1.0), 0.0)
    coverage = max(min(coverage, 1.0), 0.01)
    return round(
        effect**0.5
        * coverage**0.3
        * (0.7 if medium else 1.0)
        * metric_weight(setup, metric)
        * setup.weight(kind),
        4,
    )


def segment_text(dim: ColumnProfile, value: str, setup: Setup) -> str:
    """How a sentence names a group: "in Mumbai", "for the Monthly contract", "with overtime"."""
    label = dim.label.lower()
    if dim.semantic_type == SemanticType.boolean or value.lower() in ("yes", "no", "true", "false"):
        yes = value.lower() in ("yes", "true", "y", "1")
        return f"for {setup.plural} {'with' if yes else 'without'} {label}"
    if dim.semantic_type == SemanticType.location:
        return f"in {value}"
    return f"for {value} ({label})"


def group_phrase(dim: ColumnProfile, value: str) -> str:
    """A group inside a longer phrase: "in Sales (department)", "with overtime", "in Gurugram"."""
    label = dim.label.lower()
    if dim.semantic_type == SemanticType.boolean or value.lower() in ("yes", "no", "true", "false"):
        return f"{'with' if value.lower() in ('yes', 'true', 'y', '1') else 'without'} {label}"
    if dim.semantic_type == SemanticType.location:
        return f"in {value}"
    return f"in {value} ({label})"


def p_two_proportions(x1: float, n1: float, x2: float, n2: float) -> float:
    if min(n1, n2) <= 0:
        return 1.0
    pooled = (x1 + x2) / (n1 + n2)
    se = math.sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n2))
    if se == 0:
        return 1.0
    z = (x1 / n1 - x2 / n2) / se
    return float(2 * stats.norm.sf(abs(z)))


def p_welch(m1, v1, n1, m2, v2, n2) -> float:
    if min(n1, n2) < 2 or (v1 == 0 and v2 == 0):
        return 1.0
    result = stats.ttest_ind_from_stats(m1, math.sqrt(v1), n1, m2, math.sqrt(v2), n2, equal_var=False)
    return float(result.pvalue) if np.isfinite(result.pvalue) else 1.0


# ── Time ─────────────────────────────────────────────────────────────────────

_FREQ = {"day": "D", "week": "W-SUN", "month": "M"}
_SLACK = {"day": 0, "week": 1, "month": 3}


@dataclass
class Timeline:
    column: str
    grain: str  # for trends and period changes
    fine: str | None  # for anomalies
    start: pd.Timestamp
    end: pd.Timestamp  # last day covered by the data
    peak_months: set[int] = field(default_factory=set)

    def period_of(self, df: pd.DataFrame, grain: str) -> pd.Series:
        times = pd.to_datetime(df[self.column], errors="coerce")
        return times.dt.to_period(_FREQ[grain]).dt.start_time

    def full(self, df: pd.DataFrame, metric: Metric, grain: str | None = None) -> pd.DataFrame:
        """Metric per period, without a partial first or last period."""
        grain = grain or self.grain
        series = by_period(df, metric, self.column, grain)
        if series.empty or grain == "day":
            return series
        first_start = series["period"].iloc[0]
        last_start = series["period"].iloc[-1]
        last_end = (last_start.to_period(_FREQ[grain]).end_time).normalize()
        slack = pd.Timedelta(days=_SLACK[grain])
        if self.start > first_start + slack:
            series = series.iloc[1:]
        if self.end < last_end - slack and len(series):
            series = series.iloc[:-1]
        return series.reset_index(drop=True)


def timeline(df: pd.DataFrame, setup: Setup) -> Timeline | None:
    if not setup.time:
        return None
    times = pd.to_datetime(df[setup.time], errors="coerce").dropna()
    if len(times) < 30:
        return None
    dates = times.dt.normalize().drop_duplicates().sort_values()
    step = dates.diff().dt.days.median() if len(dates) > 2 else 1
    weekly = 6 <= (step or 0) <= 8
    start, end = times.min().normalize(), times.max().normalize() + pd.Timedelta(days=6 if weekly else 0)
    span = (end - start).days
    if span < 14:
        return None
    grain = "month" if span >= 180 else "week" if span >= 42 else "day"
    fine = "week" if grain == "month" and span >= 84 else ("day" if grain == "week" and not weekly else None)
    return Timeline(column=setup.time, grain=grain, fine=fine, start=start, end=end)


def period_name(ts: pd.Timestamp, grain: str) -> str:
    if grain == "month":
        return ts.strftime("%B %Y")
    if grain == "week":
        return f"the week of {ts.day} {ts.strftime('%b %Y')}"
    return f"{ts.day} {ts.strftime('%b %Y')}"


def _significant_change(size: float, metric: Metric, minimum: float) -> bool:
    if not math.isfinite(size):
        return False
    if metric.format in ("rate", "percent"):
        return abs(size) >= max(MIN_RATE_POINTS, minimum / 5)
    return abs(size) >= minimum


def _effect_of_change(size: float, metric: Metric) -> float:
    return abs(size) / (10 if metric.format in ("rate", "percent") else 50)


def _up_down(size: float) -> str:
    return "up" if size > 0 else "down"


# ── KPI summary ──────────────────────────────────────────────────────────────


def _latest_comparison(series: pd.DataFrame, tl: Timeline):
    """Last full period against the same period a year before (seasonal businesses compare
    that way), or else against the period just before."""
    if len(series) < 2:
        return None
    last = series.iloc[-1]
    year_ago = (
        last.period - pd.DateOffset(years=1) if tl.grain == "month" else last.period - pd.Timedelta(weeks=52)
    )
    match = series[series["period"] == year_ago]
    previous = match.iloc[0] if not match.empty else series.iloc[-2]
    return (last.value, previous.value), (
        period_name(last.period, tl.grain),
        period_name(previous.period, tl.grain),
    )


def kpi_summary(df: pd.DataFrame, setup: Setup, tl: Timeline | None) -> tuple[Finding, list[ChartSpec]]:
    facts = Facts()
    tiles: list[ChartSpec] = []
    parts_text = []
    for i, metric in enumerate(setup.kpis, start=1):
        value = evaluate(df, metric)
        display = facts.metric(f"kpi{i}", value, metric, f"{metric.label} (whole file)")
        changed = None
        delta = None
        spark = None
        if tl:
            series = tl.full(df, metric)
            spark = series.tail(24)
            compared = _latest_comparison(series, tl)
            if compared:
                (now, then), (when, before) = compared
                size, shown, fmt = change(now, then, metric)
                if math.isfinite(size):
                    worded = f"{'up' if size > 0 else 'down' if size < 0 else 'flat,'} {shown.lstrip('+-')}"
                    facts.add(
                        f"kpi{i}_change",
                        size,
                        worded,
                        fmt,
                        f"{metric.label} in {when} compared with {before}",
                    )
                    changed = f"{worded} vs {before}"
                    direction = "up" if size > 0 else "down" if size < 0 else "flat"
                    delta = {
                        "direction": direction,
                        "size": shown.lstrip("+-"),
                        "latest": when,
                        "compared_with": before,
                        "good": None
                        if direction == "flat" or metric.higher_is_better is None
                        else (direction == "up") == metric.higher_is_better,
                    }
        tiles.append(charts.kpi(metric, value, display, change=changed, spark=spark, delta=delta))
        parts_text.append(f"{metric.label}: {display}")
    finding = Finding(
        id="kpis",
        kind=FindingKind.kpi,
        title="; ".join(parts_text) + ".",
        metric=setup.main.key,
        facts=facts.items,
    )
    return finding, tiles


# ── Period change ────────────────────────────────────────────────────────────


def period_change(df: pd.DataFrame, setup: Setup, tl: Timeline | None) -> list[Finding]:
    if not tl:
        return []
    found = []
    for metric in setup.kpis:
        series = tl.full(df, metric)
        if len(series) < 3:
            continue
        last, prev = series.iloc[-1], series.iloc[-2]
        if metric.additive and prev.period.month in tl.peak_months and tl.grain == "month":
            continue  # a fall after the seasonal peak is expected, not news
        size, shown, fmt = change(last.value, prev.value, metric)
        if not _significant_change(size, metric, MIN_PERIOD_CHANGE):
            continue
        facts = Facts()
        when, before = period_name(last.period, tl.grain), period_name(prev.period, tl.grain)
        facts.text("when", when, "Latest full period")
        facts.text("before", before, "Period before")
        value = facts.metric("value", last.value, metric, f"{metric.label} in {when}")
        facts.metric("previous", prev.value, metric, f"{metric.label} in {before}")
        facts.add("change", size, shown.lstrip("+-"), fmt, f"Change from {before}")
        moved = f"{_up_down(size)} {shown.lstrip('+-')}"
        title = f"{_cap(metric.phrase)} was {value} in {when}, {moved} from {before}"
        year_ago = (
            last.period - pd.DateOffset(years=1)
            if tl.grain == "month"
            else last.period - pd.Timedelta(weeks=52)
        )
        match = series[series["period"] == year_ago]
        if not match.empty:
            yoy, yoy_shown, yoy_fmt = change(last.value, match["value"].iloc[0], metric)
            if math.isfinite(yoy):
                ago = period_name(year_ago, tl.grain)
                facts.text("year_ago", ago, "Same period a year before")
                facts.add("year_change", yoy, yoy_shown.lstrip("+-"), yoy_fmt, f"Change from {ago}")
                title += f", and {_up_down(yoy)} {yoy_shown.lstrip('+-')} on {ago}"
        found.append(
            Finding(
                id=f"period_change:{metric.key}",
                kind=FindingKind.period_change,
                title=title + ".",
                explanation=f"Compares the last full {tl.grain} in the data with the one before.",
                action=f"Check what changed in {when} and whether it will continue.",
                metric=metric.key,
                facts=facts.items,
                impact=impact(setup, FindingKind.period_change, metric, _effect_of_change(size, metric), 0.6),
                chart=charts.line(
                    f"{metric.title} by {tl.grain}",
                    metric,
                    series.tail(25),
                    tl.grain,
                    highlight=[last.period.strftime("%Y-%m-%d")],
                ),
                evidence={"periods": len(series)},
            )
        )
    return found


# ── Trend ────────────────────────────────────────────────────────────────────


def _window_value(df: pd.DataFrame, metric: Metric, periods: pd.Series, chosen) -> float:
    return evaluate(df[periods.isin(chosen)], metric)


def trend(df: pd.DataFrame, setup: Setup, tl: Timeline | None) -> list[Finding]:
    if not tl:
        return []
    found = []
    candidates = list(
        dict.fromkeys([*setup.kpis, *[m for m in setup.metrics if m.kind in ("share", "rate")]])
    )
    periods_of_rows = tl.period_of(df, tl.grain)
    for metric in candidates:
        series = tl.full(df, metric)
        if len(series) < 6:
            continue
        y = series["value"].to_numpy(dtype=float)
        fit = stats.linregress(np.arange(len(y)), y)
        if not np.isfinite(fit.rvalue) or fit.rvalue**2 < 0.4:
            continue
        k = max(2, min(3, len(series) // 4))
        start = _window_value(df, metric, periods_of_rows, series["period"].head(k))
        end = _window_value(df, metric, periods_of_rows, series["period"].tail(k))
        if metric.additive:  # totals: compare per-period averages, not k-period sums
            start, end = start / k, end / k
        size, shown, fmt = change(end, start, metric)
        if not _significant_change(size, metric, MIN_TREND) or np.sign(size) != np.sign(fit.slope):
            continue
        facts = Facts()
        first = period_name(series["period"].iloc[0], tl.grain)
        last = period_name(series["period"].iloc[-1], tl.grain)
        per = f" per {tl.grain}" if metric.additive else ""
        a = facts.metric("start", start, metric, f"{metric.label}{per}, first {k} {tl.grain}s")
        b = facts.metric("end", end, metric, f"{metric.label}{per}, last {k} {tl.grain}s")
        facts.add("change", size, shown.lstrip("+-"), fmt, "Change over the period")
        facts.text("from", first, "Start of the period")
        facts.text("to", last, "End of the period")
        facts.add("periods", len(series), str(len(series)), "count", f"Number of {tl.grain}s")
        verb = "rose" if size > 0 else "fell"
        found.append(
            Finding(
                id=f"trend:{metric.key}",
                kind=FindingKind.trend,
                title=f"{_cap(metric.phrase)}{per} {verb} steadily from {a} to {b} "
                f"between {first} and {last}.",
                explanation=f"A steady {'rise' if size > 0 else 'fall'} across {len(series)} {tl.grain}s, "
                "not a one-off.",
                action="Decide whether this trend is intended, and plan for it continuing.",
                metric=metric.key,
                facts=facts.items,
                impact=impact(setup, FindingKind.trend, metric, _effect_of_change(size, metric), 0.8),
                chart=charts.line(f"{metric.title} by {tl.grain}", metric, series, tl.grain),
                evidence={"r2": round(float(fit.rvalue**2), 3), "periods": len(series)},
            )
        )
    return found


# ── Seasonality ──────────────────────────────────────────────────────────────


def seasonality(df: pd.DataFrame, setup: Setup, tl: Timeline | None) -> list[Finding]:
    if not tl or tl.grain != "month":
        return []
    metric = setup.volume
    series = tl.full(df, metric, "month")
    series = series.assign(year=series["period"].dt.year, month=series["period"].dt.month)
    years = [y for y, g in series.groupby("year") if len(g) >= 10]
    if len(years) < 2:
        return []
    # Uplift of each calendar month over the median month of its year.
    uplift: dict[int, dict[int, float]] = {}
    for year in years:
        g = series[series["year"] == year]
        median = g["value"].median()
        for row in g.itertuples():
            uplift.setdefault(int(row.month), {})[year] = float(row.value / median - 1)
    peak_candidates = {
        m: ups for m, ups in uplift.items() if len(ups) >= 2 and all(u >= 0.25 for u in ups.values())
    }
    if not peak_candidates:
        return []
    month = max(peak_candidates, key=lambda m: float(np.mean(list(peak_candidates[m].values()))))
    peak_years = sorted(peak_candidates[month])
    peaks = {y: (month, peak_candidates[month][y]) for y in peak_years}
    tl.peak_months.add(month)
    name = calendar.month_name[month]
    facts = Facts()
    facts.text("month", name, "Peak month")
    prev_year, last_year = peak_years[-2], peak_years[-1]
    facts.text("year_prev", str(prev_year), "Earlier year")
    facts.text("year_last", str(last_year), "Latest year")
    up_prev = facts.add(
        "uplift_prev", peaks[prev_year][1] * 100, f"{peaks[prev_year][1] * 100:.0f}%", "percent",
        f"{name} {prev_year} above a typical month",
    )  # fmt: skip
    up_last = facts.add(
        "uplift_last", peaks[last_year][1] * 100, f"{peaks[last_year][1] * 100:.0f}%", "percent",
        f"{name} {last_year} above a typical month",
    )  # fmt: skip
    title = f"{name} is a peak month every year: {metric.phrase} is {up_prev} above a typical month"
    title += f" in {prev_year}"
    weaker = peaks[last_year][1] < peaks[prev_year][1] * 0.8
    if weaker:
        title += f", but only {up_last} above in {last_year}"
    else:
        title += f" and {up_last} above in {last_year}"
    return [
        Finding(
            id=f"seasonality:{metric.key}",
            kind=FindingKind.seasonality,
            title=title + ".",
            explanation=f"Compared with the median month of each year. The {name} {last_year} peak was "
            + ("weaker than the year before." if weaker else "as strong as the year before."),
            action=f"Plan stock, staff and budget around {name}"
            + (f", and look into why the {last_year} peak was smaller." if weaker else "."),
            metric=metric.key,
            facts=facts.items,
            impact=impact(
                setup, FindingKind.seasonality, metric, peaks[last_year][1] + (0.3 if weaker else 0), 0.7
            ),
            chart=charts.line(
                f"{metric.title} by month",
                metric,
                series,
                "month",
                highlight=[p.strftime("%Y-%m-%d") for p in series["period"] if p.month == month],
            ),
            evidence={"years": peak_years},
        )
    ]


# ── Anomalies ────────────────────────────────────────────────────────────────


def _neighbour_baseline(values: np.ndarray, width: int = 3) -> np.ndarray:
    base = np.full(len(values), np.nan)
    for i in range(len(values)):
        around = np.concatenate([values[max(0, i - width) : i], values[i + 1 : i + 1 + width]])
        around = around[np.isfinite(around)]
        if len(around) >= 3:
            base[i] = np.median(around)
    return base


def _spikes(series: pd.DataFrame, *, z_min: float, min_change: float) -> list[tuple[int, float, float]]:
    values = series["value"].to_numpy(dtype=float)
    if len(values) < 8:
        return []
    base = _neighbour_baseline(values)
    with np.errstate(divide="ignore", invalid="ignore"):
        resid = np.where(base > 0, values / base - 1, np.nan)
    finite = resid[np.isfinite(resid)]
    if len(finite) < 6:
        return []
    centre = np.median(finite)
    mad = np.median(np.abs(finite - centre)) * 1.4826
    if mad == 0:
        return []
    out = []
    for i, r in enumerate(resid):
        if i == 0 or not np.isfinite(r):
            continue  # the first period has only one side to compare with
        if abs((r - centre) / mad) < z_min or abs(r) < min_change:
            continue
        # A real one-off event stands apart from every other period, not just its neighbours;
        # heavy-tailed series (a few big orders) produce many "spikes" that fail this.
        others = np.delete(values, i)
        others = others[np.isfinite(others)]
        if r > 0 and values[i] < 1.5 * others.max():
            continue
        if r < 0 and values[i] * 1.5 > others.min():
            continue
        out.append((i, float(r), float(base[i])))
    return out


def _steady_partner(
    subset, setup: Setup, tl: Timeline, metric: Metric, grain, period, facts: Facts, where
) -> str:
    """For a spend spike: did the main result move with it? ("while revenue stayed at $4.1K")."""
    partner = setup.main
    if partner.key == metric.key or not partner.additive or metric.format != "money":
        return ""
    series = tl.full(subset, partner, grain)
    match = series.index[series["period"] == period]
    if not len(match):
        return ""
    i = int(match[0])
    base = _neighbour_baseline(series["value"].to_numpy(dtype=float))[i]
    value = float(series["value"].iloc[i])
    if not np.isfinite(base) or base <= 0 or value / base - 1 > 0.25:
        return ""
    shown = facts.metric("partner_value", value, partner, f"{partner.label}{where} in the same period")
    return f", with no matching rise in {partner.phrase} ({shown})"


def anomalies(df: pd.DataFrame, setup: Setup, tl: Timeline | None) -> list[Finding]:
    if not tl:
        return []
    candidates: list[Finding] = []
    metrics = [m for m in setup.kpis if m.key != "rows"]
    jobs: list[tuple[Metric, str, ColumnProfile | None, str | None]] = []
    for grain in dict.fromkeys(g for g in (tl.grain, tl.fine) if g):
        for metric in metrics:
            jobs.append((metric, grain, None, None))
    groups_grain = tl.fine or tl.grain
    for dim in setup.dimensions[:3]:
        counts = df[dim.name].astype("string").value_counts()
        if len(counts) > 8:
            continue
        for value in counts.index[counts >= MIN_GROUP_ROWS * 3]:
            for metric in metrics:
                jobs.append((metric, groups_grain, dim, str(value)))
    for metric, grain, dim, value in jobs:
        subset = df if dim is None else df[df[dim.name].astype("string") == value]
        series = tl.full(subset, metric, grain)
        if not metric.additive and series["rows"].median() < 20:
            continue  # a rate over a handful of rows jumps around by chance
        overall = dim is None
        if overall:
            z_min, min_change = (3.0, 0.3) if grain == "month" else (4.0, 0.4)
        else:
            z_min, min_change = 5.0, 0.6
        spikes = _spikes(series, z_min=z_min, min_change=min_change)
        for i, resid, base in spikes:
            period = series["period"].iloc[i]
            if metric.additive and period.month in tl.peak_months:
                continue  # the seasonal peak is reported by the seasonality check
            facts = Facts()
            where = "" if overall else f" {segment_text(dim, value, setup)}"
            when = period_name(period, grain)
            got = facts.metric("value", series["value"].iloc[i], metric, f"{metric.label}{where} in {when}")
            usual = facts.metric("usual", base, metric, f"Usual {metric.label}{where} around then")
            if resid >= 1:
                size = facts.add("size", resid + 1, f"{resid + 1:.1f}×", "ratio", "Times the usual level")
                how = f"{size} its usual level of {usual}"
            else:
                size = facts.add(
                    "size", abs(resid) * 100, f"{abs(resid) * 100:.0f}%", "percent", "Gap to usual"
                )
                how = f"{size} {'above' if resid > 0 else 'below'} its usual level of {usual}"
            facts.text("when", when, "When it happened")
            context = (
                _steady_partner(subset, setup, tl, metric, grain, period, facts, where) if resid > 0 else ""
            )
            how += context
            verb = "jumped" if resid > 0 else "dropped"
            share = 1.0 if overall else len(subset) / len(df)
            candidates.append(
                Finding(
                    id=f"anomaly:{metric.key}:{value or 'all'}:{period:%Y-%m-%d}",
                    kind=FindingKind.anomaly,
                    title=f"{_cap(metric.phrase)}{where} {verb} to {got} in {when}, {how}.",
                    explanation="An unusual period compared with the periods just before and after it.",
                    action="Check what happened then (a campaign, an outage, a data problem) "
                    "before acting on it.",
                    metric=metric.key,
                    dimension=dim.name if dim else None,
                    segment=value,
                    facts=facts.items,
                    impact=impact(
                        setup,
                        FindingKind.anomaly,
                        metric,
                        abs(math.log1p(resid)) / math.log(4),
                        0.35 * share**0.5,
                    ),
                    chart=charts.line(
                        f"{metric.label}{where} by {grain}",
                        metric,
                        series,
                        grain,
                        highlight=[period.strftime("%Y-%m-%d")],
                    ),
                    evidence={"grain": grain, "residual": round(resid, 3), "key": f"{value}|{period:%Y-%m}"},
                )
            )
    # One anomaly per group and month (a spend spike and a return drop are one event).
    best: dict[str, Finding] = {}
    for finding in sorted(candidates, key=lambda f: -f.impact):
        best.setdefault(finding.evidence.pop("key"), finding)
    return list(best.values())[:3]


# ── Segment gaps ─────────────────────────────────────────────────────────────


def _group_stats(df: pd.DataFrame, metric: Metric, dim: str) -> pd.DataFrame:
    g = by_group(df, metric, dim, min_rows=1)
    if metric.kind in ("average",) or (metric.kind == "ratio" and not metric.denominator):
        p = parts(df, metric)
        x = p["num"].where(p["den"] > 0)
        frame = pd.DataFrame({"key": df[dim].astype("string").fillna("Unknown"), "x": x, "x2": x**2})
        sq = frame.groupby("key")[["x2"]].sum().rename_axis(dim).reset_index()
        g = g.merge(sq, on=dim, how="left")
    return g


def _gap_test(row, rest, metric: Metric) -> float | None:
    if metric.kind in ("rate", "share"):
        return p_two_proportions(row["num"], row["den"], rest["num"], rest["den"])
    if "x2" in row:

        def mv(num, x2, n):
            mean = num / n
            return mean, max(x2 / n - mean**2, 0) * n / max(n - 1, 1)

        m1, v1 = mv(row["num"], row["x2"], row["den"])
        m2, v2 = mv(rest["num"], rest["x2"], rest["den"])
        return p_welch(m1, v1, row["den"], m2, v2, rest["den"])
    return None  # ratio of totals: no simple test, needs bigger groups instead


def segment_gaps(df: pd.DataFrame, setup: Setup) -> list[Finding]:
    found = []
    metrics = [m for m in setup.metrics if m.kind in ("rate", "share", "average", "ratio")]
    for metric in metrics:
        for dim in setup.dimensions:
            if dim.name in metric.used_columns():
                continue
            g = _group_stats(df, metric, dim.name)
            g = g[g["rows"] >= MIN_GROUP_ROWS]
            if len(g) < 2:
                continue
            total = g[["num", "den", "rows"] + (["x2"] if "x2" in g else [])].sum()
            overall = float(value_from(total["num"], total["den"], metric))
            if not math.isfinite(overall):
                continue
            ranked = metric.kind == "ratio" and metric.denominator and len(g) >= 3
            finding = _ranking(df, metric, dim, g, setup) if ranked else None
            finding = finding or _best_gap(metric, dim, g, total, overall, setup)
            if finding:
                found.append(finding)
    return found


def _best_gap(metric, dim, g, total, overall, setup) -> Finding | None:
    best = None
    two = len(g) == 2
    for _, row in g.iterrows():
        rest = total - row[total.index]
        rest_value = float(value_from(rest["num"], rest["den"], metric))
        if not math.isfinite(rest_value) or rest["rows"] < MIN_GROUP_ROWS:
            continue
        gap = relative_gap(row["value"], rest_value)
        points = abs(row["value"] - rest_value) * (100 if metric.format == "rate" else 1)
        if gap < MIN_GAP or (metric.format in ("rate", "percent") and points < MIN_RATE_POINTS):
            continue
        p = _gap_test(row, rest, metric)
        if p is None and min(row["rows"], rest["rows"]) < RISK_MIN_ROWS:
            continue
        if p is not None and p >= P_VALUE:
            continue
        coverage = min(row["rows"], rest["rows"]) / total["rows"]
        score = min(gap, 2.0) * coverage**0.5
        if best is None or score > best[0]:
            best = (score, row, rest_value, gap, p, coverage)
    if best is None:
        return None
    _, row, rest_value, gap, p, coverage = best
    segment = str(row[dim.name])
    facts = Facts()
    where = segment_text(dim, segment, setup)
    v = facts.metric("value", row["value"], metric, f"{metric.label} {where}")
    if two:
        other = str(g[g[dim.name] != row[dim.name]][dim.name].iloc[0])
        other_where = segment_text(dim, other, setup)
        r = facts.metric("other", rest_value, metric, f"{metric.label} {other_where}")
        title = f"{_cap(metric.phrase)} is {v} {where}, compared with {r} {other_where}."
    else:
        r = facts.metric("other", rest_value, metric, f"{metric.label} for everything else")
        title = f"{_cap(metric.phrase)} is {v} {where}, compared with {r} for everything else."
    facts.metric(
        "overall", float(value_from(total["num"], total["den"], metric)), metric, f"{metric.label} overall"
    )
    facts.add(
        "rows", row["rows"], format_value(row["rows"], "count"), "count", f"Number of {setup.plural} {where}"
    )
    higher = row["value"] > rest_value
    good = metric.higher_is_better
    tone = None if good is None else (higher == good)
    action = (
        f"Learn what works {where} and apply it elsewhere."
        if tone
        else f"Look into why {metric.phrase} differs {where}, and what can be fixed."
    )
    return Finding(
        id=f"segment_gap:{metric.key}:{dim.name}",
        kind=FindingKind.segment_gap,
        title=title,
        explanation=f"Based on {int(row['rows']):,} {setup.plural}; the difference is too big to be chance.",
        action=action,
        metric=metric.key,
        dimension=dim.name,
        segment=segment,
        facts=facts.items,
        impact=impact(
            setup, FindingKind.segment_gap, metric, min(gap, 2) / 2 * _news_value(metric), coverage * 2
        ),
        confidence="high" if p is not None else "medium",
        chart=charts.bar(
            f"{metric.title} by {dim.label.lower()}",
            metric,
            g,
            dim.name,
            dimension_label=dim.label,
            highlight=[segment],
            reference=float(value_from(total["num"], total["den"], metric)),
        ),
        evidence={
            "p_value": None if p is None else float(f"{p:.3g}"),
            "rows": int(row["rows"]),
            "where": where,
        },
    )


def _news_value(metric: Metric) -> float:
    """Outcome rates are news; a money average differing by group (pricier products cost more)
    usually is not."""
    if metric.kind in ("rate", "share"):
        return 1.0
    if metric.format == "money" and (metric.kind == "average" or not metric.denominator):
        return 0.5
    return 0.8


def _ranking(df, metric: Metric, dim: ColumnProfile, g: pd.DataFrame, setup: Setup) -> Finding | None:
    """For ratios such as return on spend: the best and worst groups."""
    g = g[g["rows"] >= RISK_MIN_ROWS / 2]
    if len(g) < 3:
        return None
    top, bottom = g.iloc[0], g.iloc[-1]
    small = bool(g["rows"].min() < RISK_MIN_ROWS)
    if relative_gap(top["value"], bottom["value"]) < 0.5:
        return None
    best, worst = (top, bottom) if metric.higher_is_better is not False else (bottom, top)
    facts = Facts()
    b = facts.metric("best", best["value"], metric, f"{metric.label} for {best[dim.name]}")
    w = facts.metric("worst", worst["value"], metric, f"{metric.label} for {worst[dim.name]}")
    total = g[["num", "den"]].sum()
    facts.metric(
        "overall", float(value_from(total["num"], total["den"], metric)), metric, f"{metric.label} overall"
    )
    facts.add("groups", len(g), str(len(g)), "count", f"Number of {dim.label.lower()} groups compared")
    facts.text("best_name", str(best[dim.name]), f"Best {dim.label.lower()}")
    facts.text("worst_name", str(worst[dim.name]), f"Weakest {dim.label.lower()}")
    best_where = segment_text(dim, str(best[dim.name]), setup)
    worst_where = segment_text(dim, str(worst[dim.name]), setup)
    gap = relative_gap(top["value"], bottom["value"])
    return Finding(
        id=f"segment_gap:{metric.key}:{dim.name}",
        kind=FindingKind.segment_gap,
        title=f"{_cap(metric.phrase)} ranges from {b} {best_where} to {w} {worst_where}.",
        explanation=f"Compared across {len(g)} {dim.label.lower()} groups.",
        action=f"Shift effort and budget towards {best[dim.name]} and review {worst[dim.name]}.",
        metric=metric.key,
        dimension=dim.name,
        segment=str(best[dim.name]),
        facts=facts.items,
        impact=impact(setup, FindingKind.segment_gap, metric, min(gap, 4) / 4, 1.0, medium=small),
        confidence="medium" if small else "high",
        chart=charts.bar(
            f"{metric.title} by {dim.label.lower()}",
            metric,
            g,
            dim.name,
            dimension_label=dim.label,
            highlight=[str(best[dim.name]), str(worst[dim.name])],
            reference=float(value_from(total["num"], total["den"], metric)),
        ),
        evidence={"groups": len(g)},
    )


# ── Concentration ────────────────────────────────────────────────────────────


def concentration(df: pd.DataFrame, setup: Setup) -> list[Finding]:
    metric = setup.volume
    if metric.key == "rows":
        return []
    found = []
    for dim in setup.dimensions:
        g = by_group(df, metric, dim.name, min_rows=1)
        if len(g) < 5 or g["value"].sum() <= 0:
            continue
        shares = g["value"] / g["value"].sum()
        cumulative = shares.cumsum()
        n = int((cumulative < 0.5).sum()) + 1
        if n > max(1, round(0.25 * len(g))):
            continue
        share = float(cumulative.iloc[n - 1])
        expected = n / len(g)
        if share - expected < 0.2:
            continue
        facts = Facts()
        names = ", ".join(str(x) for x in g[dim.name].head(n))
        s = facts.add("share", share * 100, f"{share * 100:.0f}%", "percent", f"Share of {metric.phrase}")
        facts.add("top_n", n, str(n), "count", f"Number of top {dim.label.lower()} groups")
        facts.add("groups", len(g), str(len(g)), "count", f"Number of {dim.label.lower()} groups")
        facts.text("names", names, "Top groups")
        title = (
            f"The top {n} of {len(g)} {dim.label.lower()} groups ({names}) bring {s} of {metric.phrase}."
            if n > 1
            else f"{names} alone brings {s} of {metric.phrase}, out of {len(g)} {dim.label.lower()} groups."
        )
        found.append(
            Finding(
                id=f"concentration:{dim.name}",
                kind=FindingKind.concentration,
                title=title,
                explanation="A large share depends on a few groups, which is a strength and a risk.",
                action=f"Protect the top {dim.label.lower()} groups, and test growth in the next ones.",
                metric=metric.key,
                dimension=dim.name,
                facts=facts.items,
                impact=impact(setup, FindingKind.concentration, metric, (share - expected) * 1.5, 0.8),
                chart=charts.bar(
                    f"{metric.title} by {dim.label.lower()}",
                    metric,
                    g,
                    dim.name,
                    dimension_label=dim.label,
                    highlight=[str(x) for x in g[dim.name].head(n)],
                ),
            )
        )
    return found


# ── Mix shift ────────────────────────────────────────────────────────────────


def mix_shift(df: pd.DataFrame, setup: Setup, tl: Timeline | None) -> list[Finding]:
    if not tl:
        return []
    metric = setup.volume
    times = pd.to_datetime(df[tl.column], errors="coerce")
    middle = tl.start + (tl.end - tl.start) / 2
    first, second = df[times < middle], df[times >= middle]
    if min(len(first), len(second)) < 100:
        return []
    found = []
    for dim in setup.dimensions:
        a = by_group(first, metric, dim.name, min_rows=1).set_index(dim.name)["value"]
        b = by_group(second, metric, dim.name, min_rows=1).set_index(dim.name)["value"]
        if len(a) > 10 or a.sum() <= 0 or b.sum() <= 0:
            continue
        shares = pd.concat([a / a.sum(), b / b.sum()], axis=1, keys=["before", "after"]).fillna(0)
        shares["delta"] = shares["after"] - shares["before"]
        top = shares["delta"].abs().idxmax()
        delta = float(shares.loc[top, "delta"])
        if abs(delta) < 0.05:
            continue
        facts = Facts()
        before = facts.add(
            "before", shares.loc[top, "before"] * 100, f"{shares.loc[top, 'before'] * 100:.1f}%", "percent",
            f"{top}'s share of {metric.phrase}, first half",
        )  # fmt: skip
        after = facts.add(
            "after", shares.loc[top, "after"] * 100, f"{shares.loc[top, 'after'] * 100:.1f}%", "percent",
            f"{top}'s share of {metric.phrase}, second half",
        )  # fmt: skip
        where = segment_text(dim, str(top), setup).removeprefix("for ").removeprefix("in ")
        verb = "grew" if delta > 0 else "shrank"
        table = shares.reset_index().rename(columns={"index": dim.name})
        data = [
            {
                "x": str(r[dim.name]),
                "before": round(r["before"] * 100, 2),
                "after": round(r["after"] * 100, 2),
            }
            for _, r in table.sort_values("after", ascending=False).iterrows()
        ]
        found.append(
            Finding(
                id=f"mix_shift:{dim.name}",
                kind=FindingKind.mix_shift,
                title=f"{_cap(where)}'s share of {metric.phrase} {verb} from {before} to {after} "
                "between the first and second half of the period.",
                explanation="The business mix is changing, which moves totals and averages.",
                action=f"Check whether this shift {'towards' if delta > 0 else 'away from'} {top} "
                "is intended.",
                metric=metric.key,
                dimension=dim.name,
                segment=str(top),
                facts=facts.items,
                impact=impact(setup, FindingKind.mix_shift, metric, abs(delta) * 4, 0.6),
                chart=ChartSpec(
                    type="grouped_bar",
                    title=f"Share of {metric.phrase} by {dim.label.lower()}: first vs second half",
                    x="x",
                    y="after",
                    series="before,after",
                    x_label=dim.label,
                    y_label="Share (%)",
                    y_format="percent",
                    data=data,
                    highlight=[str(top)],
                ),
            )
        )
    return found


# ── Risk groups ──────────────────────────────────────────────────────────────


def risk_groups(df: pd.DataFrame, setup: Setup) -> list[Finding]:
    found = []
    dims = [d for d in setup.dimensions if df[d.name].nunique() <= 15]
    for metric in setup.outcomes:
        bad_is_yes = metric.higher_is_better is False
        if not bad_is_yes:
            continue
        yes = yes_mask(df[metric.column], metric.positive)
        overall = float(yes[df[metric.column].notna()].mean())
        if not 0 < overall < 0.6:
            continue
        single: dict[tuple[str, str], tuple[float, float, float]] = {}  # value, yes count, rows with a value
        for d in dims:
            for _, r in by_group(df, metric, d.name, min_rows=1).iterrows():
                single[(d.name, str(r[d.name]))] = (float(r["value"]), float(r["num"]), float(r["den"]))
        candidates = []
        for i, d1 in enumerate(dims):
            for d2 in dims[i + 1 :]:
                g = by_group(df, metric, [d1.name, d2.name], min_rows=RISK_MIN_ROWS)
                for _, r in g.iterrows():
                    rate = float(r["value"])
                    a, b = str(r[d1.name]), str(r[d2.name])
                    if rate < RISK_LIFT * overall:
                        continue
                    # It must add something beyond its stronger half ("overtime" alone already explains
                    # "Gurugram with overtime"): compare with the rest of that half.
                    stronger = max(single[(d1.name, a)], single[(d2.name, b)])
                    rest_of_half = (stronger[1] - r["num"], stronger[2] - r["den"])
                    if rate < 1.2 * stronger[0] or rest_of_half[1] < MIN_GROUP_ROWS:
                        continue
                    if p_two_proportions(r["num"], r["den"], *rest_of_half) >= P_VALUE:
                        continue
                    rest_x, rest_n = yes.sum() - r["num"], yes.size - r["den"]
                    p = p_two_proportions(r["num"], r["den"], rest_x, rest_n)
                    if p >= 0.001:
                        continue
                    excess = (rate - overall) * r["rows"]
                    candidates.append((excess, d1, a, d2, b, r, p))
        for _excess, d1, a, d2, b, r, p in sorted(candidates, key=lambda c: -c[0])[:2]:
            facts = Facts()
            v = facts.metric("value", r["value"], metric, f"{metric.label} for {a} and {b}")
            o = facts.metric("overall", overall, metric, f"{metric.label} overall")
            facts.add(
                "rows", r["rows"], format_value(r["rows"], "count"), "count", f"Number of {setup.plural}"
            )
            facts.add(
                "lift", r["value"] / overall, f"{r['value'] / overall:.1f}×", "ratio", "Times the average"
            )
            who = f"{group_phrase(d1, a)} and {group_phrase(d2, b)}"
            g = by_group(df, metric, [d1.name, d2.name], min_rows=RISK_MIN_ROWS)
            g = g.assign(x=g[d1.name].astype(str) + " · " + g[d2.name].astype(str)).sort_values(
                "value", ascending=False
            )
            found.append(
                Finding(
                    id=f"risk_group:{metric.key}:{d1.name}:{d2.name}:{a}:{b}",
                    kind=FindingKind.risk_group,
                    title=f"{_cap(metric.phrase)} is {v} for {setup.plural} {who}, against {o} overall.",
                    explanation=f"This combination stands out more than either part does on its own "
                    f"({int(r['rows']):,} {setup.plural}).",
                    action=f"Look into {setup.plural} {who} first: it is where {metric.phrase} is highest.",
                    metric=metric.key,
                    dimension=f"{d1.name} + {d2.name}",
                    segment=f"{a} + {b}",
                    facts=facts.items,
                    impact=impact(
                        setup,
                        FindingKind.risk_group,
                        metric,
                        (r["value"] / overall - 1) / 2,
                        r["rows"] / len(df) * 3,
                    ),
                    chart=charts.bar(
                        f"{metric.title} by {d1.label.lower()} and {d2.label.lower()}",
                        metric,
                        g,
                        "x",
                        dimension_label=f"{d1.label} · {d2.label}",
                        highlight=[f"{a} · {b}"],
                        reference=overall,
                    ),
                    evidence={"p_value": float(f"{p:.3g}"), "rows": int(r["rows"])},
                )
            )
    return found
