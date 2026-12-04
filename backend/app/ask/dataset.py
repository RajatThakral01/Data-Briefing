"""The table Ask AI can query, and the description of it that Claude sees.

- Identity columns (names, emails, phones, IDs) are replaced by stable
  pseudonyms ("Customer 0042"): counting distinct customers still works, but a
  real name or email can never come back in an answer.
- Other private columns (salary, sick leave) stay, but the validator only lets
  them be used inside aggregates over groups of at least ten rows.
- Columns hidden during cleaning are left out.
- Claude sees the schema and, for public grouping columns only, their values.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import pandas as pd

from app.insights.metrics import Metric
from app.insights.playbooks import Setup, build_setup
from app.pipeline.cleaning import CleaningPlan
from app.pipeline.models import PERSONAL_TYPES, ColumnProfile, DatasetProfile, Role, SemanticType

TABLE = "data"
MAX_LISTED_VALUES = 40


@dataclass
class Queryable:
    frame: pd.DataFrame
    setup: Setup
    identity: set[str] = field(default_factory=set)
    private: set[str] = field(default_factory=set)
    columns: list[ColumnProfile] = field(default_factory=list)

    @property
    def profile(self) -> DatasetProfile:
        return self.setup.profile

    def column(self, name: str) -> ColumnProfile | None:
        return next((c for c in self.columns if c.name == name), None)


def quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


_PREFIX_SKIP = {
    "id",
    "name",
    "email",
    "mail",
    "phone",
    "mobile",
    "number",
    "no",
    "full",
    "work",
    "contact",
    "pan",
}


def _pseudonym_prefix(column: ColumnProfile) -> str:
    """ "Customer Email" -> "Customer"; "Full Name" -> "Person"."""
    useful = [w for w in re.findall(r"[A-Za-z]+", column.label) if w.lower() not in _PREFIX_SKIP]
    return useful[0].capitalize() if useful else "Person"


def pseudonymise(series: pd.Series, prefix: str) -> pd.Series:
    """Same value -> same pseudonym, numbered in order of first appearance."""
    codes, uniques = pd.factorize(series.astype("string"), use_na_sentinel=True)
    width = max(4, len(str(len(uniques))))
    labels = [f"{prefix} {i + 1:0{width}d}" for i in range(len(uniques))]
    return pd.Series([labels[c] if c >= 0 else None for c in codes], index=series.index, dtype="string")


def prepare(df: pd.DataFrame, profile: DatasetProfile, plan: CleaningPlan | None = None) -> Queryable:
    hidden = set(plan.hidden_columns) if plan else set()
    setup = build_setup(df, profile, plan)
    frame = pd.DataFrame(index=df.index)
    identity: set[str] = set()
    private: set[str] = set()
    columns = []
    for column in profile.columns:
        if column.name not in df.columns or column.name in hidden:
            continue
        series = df[column.name]
        is_person = column.semantic_type in PERSONAL_TYPES
        if is_person or (column.semantic_type == SemanticType.identifier and column.sensitivity.is_private):
            series = pseudonymise(series, _pseudonym_prefix(column))
            identity.add(column.name)
        elif column.sensitivity.is_private:
            private.add(column.name)
        frame[column.name] = series
        columns.append(column)
    return Queryable(
        frame=frame.reset_index(drop=True), setup=setup, identity=identity, private=private, columns=columns
    )


# ── What Claude sees ─────────────────────────────────────────────────────────


def _sql_type(series: pd.Series) -> str:
    if pd.api.types.is_datetime64_any_dtype(series):
        return "TIMESTAMP"
    if pd.api.types.is_bool_dtype(series):
        return "BOOLEAN"
    if pd.api.types.is_integer_dtype(series):
        return "BIGINT"
    if pd.api.types.is_float_dtype(series):
        return "DOUBLE"
    return "VARCHAR"


def formula(metric: Metric) -> str | None:
    """The SQL that the dashboard uses for a metric, so answers match it."""
    if metric.kind == "rate":
        col = quote(metric.column)
        return (
            f"AVG(CASE WHEN {col} = '{metric.positive}' THEN 1.0 ELSE 0.0 END) "
            f"(rows where {col} is not empty; a fraction between 0 and 1)"
        )
    if metric.kind == "share":
        col = quote(metric.column)
        return f"AVG(CASE WHEN {col} > 0 THEN 1.0 ELSE 0.0 END) (a fraction between 0 and 1)"
    if metric.kind == "ratio":
        numerator = f"SUM({quote(metric.numerator)})"
        denominator = f"SUM({quote(metric.denominator)})" if metric.denominator else "COUNT(*)"
        return f"{numerator} / NULLIF({denominator}, 0)"
    if metric.kind == "sum":
        return f"SUM({quote(metric.column)})"
    if metric.kind == "average":
        return f"AVG({quote(metric.column)})"
    if metric.kind == "count":
        return "COUNT(*)"
    return None


def schema_for_prompt(q: Queryable) -> dict:
    columns = []
    for column in q.columns:
        series = q.frame[column.name]
        entry = {
            "name": column.name,
            "sql_type": _sql_type(series),
            "label": column.label,
            "meaning": column.description,
            "kind": column.semantic_type.value,
            "role": column.role.value,
        }
        if column.unit:
            entry["unit"] = column.unit
        if column.synonyms:
            entry["also_called"] = column.synonyms[:6]
        if column.positive_value:
            entry["yes_value"] = column.positive_value
        if column.name in q.identity:
            entry["note"] = (
                "Pseudonymised (e.g. 'Customer 0042'): use only to count or group, never to list people."
            )
            entry["distinct_values"] = int(series.nunique())
        elif column.name in q.private:
            entry["note"] = "Private: only inside AVG, SUM, COUNT or MEDIAN, and return COUNT(*) too."
        elif column.role in (Role.dimension,) or column.semantic_type == SemanticType.boolean:
            values = series.dropna().astype("string").value_counts()
            if len(values) <= MAX_LISTED_VALUES:
                entry["values"] = list(values.index)
            else:
                entry["top_values"] = list(values.index[:15])
        if column.role == Role.time:
            times = pd.to_datetime(series, errors="coerce").dropna()
            if len(times):
                entry["range"] = f"{times.min():%Y-%m-%d} to {times.max():%Y-%m-%d}"
        columns.append(entry)
    metrics = [
        {"name": m.label, "sql": formula(m)}
        for m in q.setup.metrics
        if formula(m) and (m.derived or m.kind == "rate")
    ]
    return {
        "table": TABLE,
        "rows": len(q.frame),
        "each_row_is": q.profile.row_meaning,
        "domain": q.profile.domain.value,
        "main_metric": q.setup.main.label,
        "columns": columns,
        "business_metrics": metrics,
    }
