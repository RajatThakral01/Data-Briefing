"""Domain playbooks: which metrics, KPIs and pattern checks matter for a dataset.

Everything is matched on the Column Intelligence profile (types, roles,
labels), never on fixed column names, so any retail file gets an average order
value and any marketing file a return on spend.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import pandas as pd

from app.insights.metrics import MIN_GROUP_ROWS, Metric
from app.insights.models import FindingKind
from app.pipeline import parsing
from app.pipeline.cleaning import CleaningPlan, row_nouns
from app.pipeline.models import (
    PERSONAL_TYPES,
    Aggregation,
    ColumnProfile,
    DatasetProfile,
    Domain,
    Role,
    SemanticType,
)

_REVENUE = re.compile(r"revenue|sales|amount|gmv|income|turnover|mrr|arr|order value|value", re.I)
_SPEND = re.compile(r"spend|cost|budget|expense|ad ?spend", re.I)
_DISCOUNT = re.compile(r"discount|coupon|\bpromo\b|promo code", re.I)
_CONVERSIONS = re.compile(r"conversion|purchase|signup|order", re.I)
_CLICKS = re.compile(r"\bclicks?\b", re.I)
_IMPRESSIONS = re.compile(r"impression|views?\b|reach", re.I)
_BAD_OUTCOME = re.compile(
    r"churn|attrition|left|leave|return|refund|cancel|default|fraud|complaint|ticket|sick|late|delay|"
    r"defect|error|days since",
    re.I,
)
_NEUTRAL = re.compile(r"spend|cost|budget|expense|discount", re.I)
_COHORT_DATE = re.compile(
    r"sign ?up|hire|\bjoin|start date|started|birth|\bdob\b|created|registered|onboard|enrol|first seen",
    re.I,
)

_FORMATS = {
    SemanticType.money: "money",
    SemanticType.percent: "percent",
    SemanticType.count: "count",
    SemanticType.quantity: "count",
    SemanticType.boolean: "rate",
}
IDENTITY_TYPES = PERSONAL_TYPES | {SemanticType.identifier}

# How much each kind of pattern matters, by domain (default 1.0).
_WEIGHTS: dict[Domain, dict[FindingKind, float]] = {
    Domain.saas: {FindingKind.segment_gap: 1.2, FindingKind.risk_group: 1.2, FindingKind.driver: 1.3},
    Domain.hr: {FindingKind.segment_gap: 1.2, FindingKind.risk_group: 1.2, FindingKind.driver: 1.3},
    Domain.marketing: {FindingKind.segment_gap: 1.3, FindingKind.anomaly: 1.2},
    Domain.retail: {FindingKind.seasonality: 1.2, FindingKind.mix_shift: 1.1},
    Domain.ecommerce: {FindingKind.seasonality: 1.2, FindingKind.mix_shift: 1.1},
}


@dataclass
class Setup:
    profile: DatasetProfile
    metrics: list[Metric]
    main: Metric
    kpis: list[Metric]
    dimensions: list[ColumnProfile]
    time: str | None  # an event timeline (order date, week), never a signup/hire date
    private_numeric: list[ColumnProfile]
    singular: str
    plural: str
    weights: dict[FindingKind, float] = field(default_factory=dict)
    period: tuple[pd.Timestamp, pd.Timestamp] | None = None  # first and last date in the file

    def metric(self, key: str) -> Metric | None:
        return next((m for m in self.metrics if m.key == key), None)

    def weight(self, kind: FindingKind) -> float:
        return self.weights.get(kind, 1.0)

    @property
    def volume(self) -> Metric:
        """The total that seasonality, concentration and mix are measured on: the main metric
        when it adds up, else revenue, else the number of rows."""
        if self.main.additive:
            return self.main
        money = [m for m in self.metrics if m.kind == "sum" and m.format == "money"]
        revenue = next(
            (m for m in money if _REVENUE.search(f"{m.key} {m.label}") and not _SPEND.search(m.key)), None
        )
        return revenue or next(m for m in self.metrics if m.key == "rows")

    @property
    def outcomes(self) -> list[Metric]:
        return [m for m in self.metrics if m.kind == "rate"]


def _text(column: ColumnProfile) -> str:
    return f"{column.name} {column.label}"


def _direction(column: ColumnProfile) -> bool | None:
    text = _text(column)
    if _BAD_OUTCOME.search(text):
        return False
    if _NEUTRAL.search(text):
        return None
    return True


def _positive(column: ColumnProfile, df: pd.DataFrame) -> str | None:
    if column.positive_value:
        return column.positive_value
    pair = parsing.bool_values(df[column.name]) if column.name in df else None
    return pair[0] if pair else None


def rate_noun(label: str) -> str:
    """ "Churned" -> "churn rate", "Attrition" -> "attrition rate", "Return rate" -> "return rate"."""
    words = label.strip().lower()
    if words.endswith(" rate"):
        return words
    if words in _RATE_NOUNS:
        return f"{_RATE_NOUNS[words].lower()} rate"
    if words.endswith("ned") and len(words) > 5:  # churned, returned
        words = words[:-2]
    return f"{words} rate"


# Yes/no columns are often named with a past participle; the rate reads better with the noun.
_RATE_NOUNS = {
    "returned": "Return",
    "churned": "Churn",
    "cancelled": "Cancellation",
    "canceled": "Cancellation",
    "converted": "Conversion",
    "defaulted": "Default",
    "refunded": "Refund",
    "renewed": "Renewal",
    "retained": "Retention",
    "clicked": "Click",
    "opened": "Open",
    "subscribed": "Subscription",
    "delayed": "Delay",
}


def _per_noun(label: str) -> str:
    """The thing in "Cost per ...": one plural word made singular (Conversions → conversion, Signups →
    signup); anything longer ("Sales made") reads badly after "per", so the generic word is used."""
    words = label.lower().split()
    if len(words) == 1 and words[0].endswith("s") and not words[0].endswith("ss") and len(words[0]) > 3:
        return words[0][:-1]
    return "conversion"


def _rate_word(column: ColumnProfile) -> str:
    """A label that reads as a phrase ("Left the company") makes an awkward rate; a one-word column
    name ("Attrition", "Churned") makes a natural one ("attrition rate", "churn rate")."""
    label, name = column.label.strip(), column.name.strip()
    for word in (label, name):
        if word.lower() in _RATE_NOUNS:
            return _RATE_NOUNS[word.lower()]
    if label.lower().endswith(" rate") or len(label.split()) == 1:
        return label
    if len(name.split()) == 1 and name.isalpha():
        return name
    return label


def base_metric(column: ColumnProfile, df: pd.DataFrame, *, is_main: bool = False) -> Metric | None:
    agg = column.aggregation
    if agg == Aggregation.rate or column.semantic_type == SemanticType.boolean:
        positive = _positive(column, df)
        if not positive:
            return None
        return Metric(
            key=column.name,
            label=column.label,
            kind="rate",
            format="rate",
            column=column.name,
            positive=positive,
            higher_is_better=_direction(column),
            is_main=is_main,
            noun=rate_noun(_rate_word(column)),
        )
    if agg not in (Aggregation.sum, Aggregation.average):
        return None
    unit = column.unit if column.semantic_type != SemanticType.percent else None
    return Metric(
        key=column.name,
        label=column.label,
        kind="sum" if agg == Aggregation.sum else "average",
        format=_FORMATS.get(column.semantic_type, "number"),
        column=column.name,
        unit=unit,
        higher_is_better=_direction(column),
        is_main=is_main,
    )


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _derived(
    sums: list[Metric], all_metrics: list[Metric], profile: DatasetProfile, singular: str, plural: str
):
    money = [m for m in sums if m.format == "money"]
    revenue = next(
        (m for m in money if _REVENUE.search(f"{m.key} {m.label}") and not _SPEND.search(m.key)), None
    )
    spend = next((m for m in money if _SPEND.search(f"{m.key} {m.label}")), None)
    counts = [m for m in sums if m.format == "count"]
    out: list[Metric] = []
    if (
        revenue
        and profile.domain in (Domain.retail, Domain.ecommerce, Domain.sales, Domain.generic)
        and not spend
    ):
        out.append(
            Metric(
                key="avg_value",
                label=f"Average {singular} value",
                kind="ratio",
                format="money",
                numerator=revenue.column,
                unit=revenue.unit,
                derived=True,
            )
        )
    discount = next((m for m in all_metrics if m.column and _DISCOUNT.search(f"{m.key} {m.label}")), None)
    if discount:
        out.append(
            Metric(
                key="discount_share",
                label=f"Share of {plural} with a discount",
                kind="share",
                format="rate",
                column=discount.column,
                higher_is_better=None,
                derived=True,
            )
        )
    if revenue and spend:
        out.append(
            Metric(
                key="return_on_spend",
                label="Return on spend",
                kind="ratio",
                format="ratio",
                numerator=revenue.column,
                denominator=spend.column,
                derived=True,
            )
        )
        conversions = next((m for m in counts if _CONVERSIONS.search(m.key)), None)
        if conversions:
            out.append(
                Metric(
                    key="cost_per_conversion",
                    label=f"Cost per {_per_noun(conversions.label)}",
                    kind="ratio",
                    format="money",
                    numerator=spend.column,
                    denominator=conversions.column,
                    unit=spend.unit,
                    higher_is_better=False,
                    derived=True,
                )
            )
    clicks = next((m for m in counts if _CLICKS.search(m.key)), None)
    impressions = next((m for m in counts if _IMPRESSIONS.search(m.key)), None)
    if clicks and impressions:
        out.append(
            Metric(
                key="click_rate",
                label="Click-through rate",
                kind="ratio",
                format="rate",
                numerator=clicks.column,
                denominator=impressions.column,
                derived=True,
            )
        )
    return out


_EVENT_DATE = re.compile(
    r"\b(week|month|day|quarter|period|order|transaction|sale|invoice|payment|event)\b", re.I
)


def _is_event_time(column: ColumnProfile) -> bool:
    """Order dates and reporting weeks are a timeline; signup or hire dates describe people."""
    text = _text(column)
    return bool(_EVENT_DATE.search(text)) or not _COHORT_DATE.search(text)


def _usable_dimension(column: ColumnProfile, df: pd.DataFrame, main: str | None) -> bool:
    # A yes/no column that is not a bad outcome ("Overtime", "Has discount") also splits groups.
    yes_no_split = (
        column.semantic_type == SemanticType.boolean
        and column.name != main
        and _direction(column) is not False
    )
    if (column.role != Role.dimension and not yes_no_split) or column.sensitivity.is_private:
        return False
    if column.semantic_type in IDENTITY_TYPES or column.name not in df:
        return False
    counts = df[column.name].astype("string").fillna("Unknown").value_counts()
    big = int((counts >= MIN_GROUP_ROWS).sum())
    return big >= 2 and len(counts) <= 30


def _pick_kpis(main: Metric, metrics: list[Metric], rows: Metric, domain: Domain) -> list[Metric]:
    by_key = {m.key: m for m in metrics}
    order: list[str | None] = [main.key]
    sums = [m for m in metrics if m.kind == "sum" and not m.derived]
    money = [m.key for m in sums if m.format == "money"]
    rates = [m.key for m in metrics if m.kind == "rate"]
    averages = [m.key for m in metrics if m.kind == "average" and m.format in ("number", "percent")]
    if domain == Domain.marketing:
        order += [*money, "return_on_spend", "cost_per_conversion", "click_rate"]
    elif domain in (Domain.saas, Domain.hr):
        order += [rows.key, *rates, *money, *averages]
    else:
        order += [rows.key, "avg_value", *money, *rates, "discount_share", *averages]
    picked: list[Metric] = []
    for key in order:
        metric = rows if key == rows.key else by_key.get(key)
        if metric and metric not in picked:
            picked.append(metric)
    return picked[:4]


def build_setup(df: pd.DataFrame, profile: DatasetProfile, plan: CleaningPlan | None = None) -> Setup:
    hidden = set(plan.hidden_columns) if plan else set()
    singular, plural = row_nouns(profile)
    columns = [c for c in profile.columns if c.name not in hidden and c.name in df.columns]

    metrics: list[Metric] = []
    for column in columns:
        if column.role != Role.metric or column.sensitivity.is_private:
            continue
        metric = base_metric(column, df, is_main=column.name == profile.main_metric)
        if metric:
            metrics.append(metric)
    rows = Metric(
        key="rows",
        label=_cap(plural),
        kind="count",
        format="count",
        higher_is_better=None,
        noun=f"number of {plural}",
    )
    metrics += _derived([m for m in metrics if m.kind == "sum"], metrics, profile, singular, plural)
    metrics.append(rows)

    main = next((m for m in metrics if m.is_main), None) or rows
    times = [c for c in columns if c.role == Role.time]
    time = next((c.name for c in times if _is_event_time(c)), None)
    cohort = next((c.name for c in times if not _is_event_time(c)), None)
    dimensions = [c for c in columns if _usable_dimension(c, df, profile.main_metric)]
    private_numeric = [
        c
        for c in columns
        if c.sensitivity.is_private
        and c.semantic_type not in IDENTITY_TYPES
        and c.role == Role.metric
        and pd.api.types.is_numeric_dtype(df[c.name])
    ]
    return Setup(
        profile=profile,
        metrics=metrics,
        main=main,
        kpis=_pick_kpis(main, metrics, rows, profile.domain),
        dimensions=dimensions,
        time=time,
        private_numeric=private_numeric,
        singular=singular,
        plural=plural,
        weights=_WEIGHTS.get(profile.domain, {}),
        period=_period(df, time or cohort),
    )


def _period(df: pd.DataFrame, column: str | None) -> tuple[pd.Timestamp, pd.Timestamp] | None:
    if not column:
        return None
    times = pd.to_datetime(df[column], errors="coerce").dropna()
    return (times.min(), times.max()) if len(times) else None
