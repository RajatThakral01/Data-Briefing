"""Data model of the insights engine: facts, findings, charts and the briefing."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field

ValueFormat = Literal["money", "percent", "rate", "count", "number", "ratio", "text"]


class Fact(BaseModel):
    """One number computed by code. The only way a number reaches the user."""

    id: str
    value: float | None = None
    display: str
    format: ValueFormat = "number"
    label: str = ""  # what the number is, for the briefing writer


class FindingKind(StrEnum):
    kpi = "kpi"
    period_change = "period_change"
    trend = "trend"
    seasonality = "seasonality"
    segment_gap = "segment_gap"
    concentration = "concentration"
    mix_shift = "mix_shift"
    anomaly = "anomaly"
    risk_group = "risk_group"
    driver = "driver"


class ChartSpec(BaseModel):
    """Engine-agnostic chart description; the frontend picks colours and layout."""

    type: Literal["kpi", "line", "bar", "grouped_bar", "stacked_bar", "table"]
    title: str
    x: str | None = None
    y: str | None = None
    series: str | None = None
    x_label: str | None = None
    y_label: str | None = None
    y_format: ValueFormat = "number"
    unit: str | None = None
    data: list[dict[str, Any]] = Field(default_factory=list)
    reference: dict[str, Any] | None = None
    highlight: list[str] = Field(default_factory=list)
    horizontal: bool = False


class Finding(BaseModel):
    id: str
    kind: FindingKind
    title: str  # complete sentence written by code, numbers included
    explanation: str = ""  # one or two sentences of context, written by code
    action: str = ""  # template suggestion, used when the AI briefing is unavailable
    metric: str | None = None
    dimension: str | None = None
    segment: str | None = None
    facts: dict[str, Fact] = Field(default_factory=dict)
    impact: float = 0.0
    confidence: Literal["high", "medium"] = "high"
    chart: ChartSpec | None = None
    evidence: dict[str, Any] = Field(default_factory=dict)


class Driver(BaseModel):
    feature: str
    label: str
    importance: float  # share of the explained signal, 0-1
    summary: str  # e.g. "Monthly: 23.6% vs Annual: 5.0%"
    high_group: str
    high_value: float
    low_group: str
    low_value: float


class DriverAnalysis(BaseModel):
    target: str
    target_label: str
    model_score: float
    score_name: Literal["roc_auc", "r2"]
    drivers: list[Driver]


class BriefingSection(BaseModel):
    finding_id: str
    headline: str
    story: str
    action: str


class Briefing(BaseModel):
    headline: str
    summary: str
    sections: list[BriefingSection]
    generated_by: Literal["ai", "template"]


class Period(BaseModel):
    column: str
    start: str
    end: str
    grain: Literal["day", "week", "month"]


class Dashboard(BaseModel):
    kpis: list[ChartSpec]
    charts: list[ChartSpec]


class PendingFix(BaseModel):
    """One unanswered cleaning question and what it alone would do to the main number."""

    fix_id: str
    kind: str
    question: str
    change: str | None = None  # "-24.7%" or "+1.2 pts"; None when it doesn't move the number
    change_pct: float = 0.0  # size of the change in percent, for ordering
    rows_change: int = 0  # rows it would remove (negative) or add


class PendingFixes(BaseModel):
    """What the open questions in "What we fixed" would change, all together and one by one."""

    metric: str
    now: str | None
    with_fixes: str | None
    change: str | None = None
    change_pct: float = 0.0
    rows_now: int
    rows_with_fixes: int
    noticeable: bool  # moves the main number enough to warn on the headline
    fixes: list[PendingFix]


class Analysis(BaseModel):
    title: str
    domain: str
    row_count: int
    period: Period | None = None
    findings: list[Finding]  # ranked; the briefing covers the first few
    drivers: DriverAnalysis | None = None
    dashboard: Dashboard
    briefing: Briefing
    timings: dict[str, float] = Field(default_factory=dict)
    pending_fixes: PendingFixes | None = None  # None: no open questions (or a report saved before this)
