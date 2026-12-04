"""Business metrics: one definition, one way to compute them, one way to show them.

Every metric reduces to per-row (numerator, denominator) parts, so the same
code computes it for the whole file, per group, or per period:

    sum / count   value = Σ numerator
    average       value = Σ x / Σ [x present]
    rate          value = Σ [x is the "yes" value] / Σ [x present]   (a fraction)
    share         value = Σ [x > 0] / Σ [x present]                   (a fraction)
    ratio         value = Σ numerator / Σ denominator (or / rows)
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd

from app.insights.models import ValueFormat
from app.pipeline import parsing

MetricKind = Literal["sum", "count", "average", "rate", "share", "ratio"]
MIN_GROUP_ROWS = 10  # smallest group ever reported (privacy and reliability)


@dataclass(frozen=True)
class Metric:
    key: str
    label: str
    kind: MetricKind
    format: ValueFormat
    column: str | None = None
    positive: str | None = None
    numerator: str | None = None
    denominator: str | None = None
    unit: str | None = None
    higher_is_better: bool | None = True
    is_main: bool = False
    derived: bool = False
    noun: str | None = None  # how sentences name it: "churn rate", "revenue"

    @property
    def title(self) -> str:
        """For chart titles: "Return rate" rather than the column's "Returned"."""
        if not self.noun:
            return self.label
        noun = self.noun.removeprefix("number of ")  # "Order lines", not "Number of order lines"
        return noun[:1].upper() + noun[1:]

    @property
    def phrase(self) -> str:
        if self.noun:
            return self.noun
        label = self.label
        if label[:2].isupper():  # "NPS", "MRR"
            return label
        if label.istitle():  # "Days Since Last Login" -> "days since last login"
            return label.lower()
        return label[:1].lower() + label[1:]

    @property
    def additive(self) -> bool:
        """Totals add up across groups and periods (shares of a total make sense)."""
        return self.kind in ("sum", "count")

    def used_columns(self) -> set[str]:
        return {c for c in (self.column, self.numerator, self.denominator) if c}


# ── Computing ────────────────────────────────────────────────────────────────


def _numbers(series: pd.Series) -> pd.Series:
    if pd.api.types.is_bool_dtype(series):
        return series.astype(float)
    if pd.api.types.is_numeric_dtype(series):
        return series.astype(float)
    return parsing.to_number(series).astype(float)


def yes_mask(series: pd.Series, positive: str) -> pd.Series:
    text = series.astype("string").str.strip().str.casefold()
    return (text == positive.strip().casefold()).fillna(False).astype(bool)


def parts(df: pd.DataFrame, metric: Metric) -> pd.DataFrame:
    """Per-row numerator and denominator for the metric."""
    index = df.index
    if metric.kind == "count":
        num = pd.Series(1.0, index=index)
        den = num
    elif metric.kind == "ratio":
        num = _numbers(df[metric.numerator]).fillna(0.0)
        den = (
            _numbers(df[metric.denominator]).fillna(0.0)
            if metric.denominator
            else pd.Series(1.0, index=index)
        )
    else:
        raw = df[metric.column]
        present = raw.notna()
        if parsing.is_text(raw):
            present &= raw.astype("string").str.strip().fillna("") != ""
        if metric.kind == "rate":
            num = (yes_mask(raw, metric.positive or "yes") & present).astype(float)
        elif metric.kind == "share":
            num = ((_numbers(raw) > 0) & present).astype(float)
        else:
            num = _numbers(raw).where(present, 0.0).fillna(0.0)
            present &= _numbers(raw).notna()
        den = present.astype(float)
    return pd.DataFrame({"num": num.to_numpy(dtype=float), "den": den.to_numpy(dtype=float)}, index=index)


def value_from(num: float | np.ndarray, den: float | np.ndarray, metric: Metric):
    if metric.kind in ("sum", "count"):
        return num
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(np.asarray(den) > 0, np.asarray(num) / np.where(np.asarray(den) > 0, den, 1), np.nan)


def evaluate(df: pd.DataFrame, metric: Metric) -> float:
    p = parts(df, metric)
    value = value_from(p["num"].sum(), p["den"].sum(), metric)
    return float(value)


def by_group(
    df: pd.DataFrame, metric: Metric, keys: str | list[str], *, min_rows: int = MIN_GROUP_ROWS
) -> pd.DataFrame:
    """Metric per group, with row counts. Groups smaller than ``min_rows`` are dropped."""
    keys = [keys] if isinstance(keys, str) else keys
    p = parts(df, metric)
    frame = pd.concat([df[keys].astype("string").fillna("Unknown"), p], axis=1)
    frame["rows"] = 1
    out = frame.groupby(keys, observed=True, sort=False)[["num", "den", "rows"]].sum().reset_index()
    out["value"] = value_from(out["num"].to_numpy(), out["den"].to_numpy(), metric)
    out = out[(out["rows"] >= min_rows) & out["value"].notna()]
    return out.sort_values("value", ascending=False).reset_index(drop=True)


def by_period(df: pd.DataFrame, metric: Metric, time_column: str, grain: str) -> pd.DataFrame:
    """Metric per period ("week" starts Monday, "month" uses the first day)."""
    times = pd.to_datetime(df[time_column], errors="coerce")
    period = times.dt.to_period({"day": "D", "week": "W-SUN", "month": "M"}[grain]).dt.start_time
    p = parts(df, metric)
    frame = p.assign(period=period, rows=1).dropna(subset=["period"])
    out = frame.groupby("period")[["num", "den", "rows"]].sum().reset_index()
    out["value"] = value_from(out["num"].to_numpy(), out["den"].to_numpy(), metric)
    return out.sort_values("period").reset_index(drop=True)


# ── Showing ──────────────────────────────────────────────────────────────────


def _trim(text: str) -> str:
    return text.rstrip("0").rstrip(".") if "." in text else text


_CURRENCY = {"$", "₹", "€", "£", "¥"}


def format_value(value: float | None, fmt: ValueFormat, unit: str | None = None) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "n/a"
    v = float(value)
    if fmt == "rate":
        return f"{v * 100:.1f}%"
    if fmt == "percent":
        return f"{v:.1f}%"
    if fmt == "ratio":
        return f"{v:.1f}×" if abs(v) < 100 else f"{v:,.0f}×"
    if fmt == "money":
        symbol = unit or ""
        sign = "-" if v < 0 else ""
        a = abs(v)
        if symbol == "₹":  # Indian lakh / crore
            if a >= 1e7:
                return f"{sign}₹{_trim(f'{a / 1e7:.2f}')} Cr"
            if a >= 1e5:
                return f"{sign}₹{_trim(f'{a / 1e5:.2f}')} L"
        else:
            if a >= 1e9:
                return f"{sign}{symbol}{_trim(f'{a / 1e9:.2f}')}B"
            if a >= 1e6:
                return f"{sign}{symbol}{_trim(f'{a / 1e6:.2f}')}M"
            if a >= 1e4:
                return f"{sign}{symbol}{_trim(f'{a / 1e3:.1f}')}K"
        if a >= 100 or a == int(a):
            return f"{sign}{symbol}{a:,.0f}"
        return f"{sign}{symbol}{a:,.2f}"
    if fmt == "count":
        if abs(v) >= 1e6:
            return f"{_trim(f'{v / 1e6:.2f}')}M"
        return f"{v:,.0f}"
    text = f"{v:,.0f}" if abs(v) >= 100 else _trim(f"{v:,.1f}")
    if unit in _CURRENCY:  # "$9.7", not "9.7 $"
        return f"-{unit}{text.lstrip('-')}" if v < 0 else f"{unit}{text}"
    return f"{text} {unit}" if unit and unit not in ("%",) else text


def show(value: float | None, metric: Metric) -> str:
    return format_value(value, metric.format, metric.unit)


def change(new: float, old: float, metric: Metric) -> tuple[float, str, str]:
    """Return (size, display, fact format) of a change.

    Rates and percentages change in points ("+4.2 pts"); everything else in percent.
    """
    if metric.format in ("rate", "percent"):
        points = (new - old) * (100 if metric.format == "rate" else 1)
        return points, f"{points:+.1f} pts", "number"
    if not old:
        return math.nan, "n/a", "percent"
    pct = (new / old - 1) * 100
    return pct, f"{pct:+.1f}%", "percent"


def relative_gap(a: float, b: float) -> float:
    """Size of a difference relative to the smaller value (0.5 = 50% higher)."""
    low = min(abs(a), abs(b))
    if low == 0:
        return math.inf if a != b else 0.0
    return abs(a - b) / low
