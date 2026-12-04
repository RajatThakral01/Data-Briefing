"""Code facts about every column: the evidence Column Intelligence reasons from."""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from app.pipeline import parsing
from app.privacy import detectors

SAMPLE_SIZE = 1000


@dataclass
class ColumnFacts:
    name: str
    storage: str  # number | text | datetime | bool
    row_count: int
    non_null: int
    missing_pct: float
    unique_count: int
    unique_ratio: float
    numeric_rate: float  # share of non-null values that parse as numbers
    date_rate: float  # share that parse as dates
    bool_pair: tuple[str, str] | None  # (positive, negative) if a yes/no column
    is_integer: bool
    minimum: float | None
    maximum: float | None
    mean: float | None
    median: float | None
    currency: str | None
    percent_sign: bool
    avg_length: float
    top_values: list[tuple[str, int]] = field(default_factory=list)
    examples: list[str] = field(default_factory=list)
    detection: detectors.Detection = detectors.PUBLIC

    @property
    def is_numeric(self) -> bool:
        return self.non_null > 0 and self.numeric_rate >= 0.9

    @property
    def is_date(self) -> bool:
        return self.non_null > 0 and self.date_rate >= 0.8


def _storage(series: pd.Series) -> str:
    if pd.api.types.is_bool_dtype(series.dtype):
        return "bool"
    if pd.api.types.is_numeric_dtype(series.dtype):
        return "number"
    if pd.api.types.is_datetime64_any_dtype(series.dtype):
        return "datetime"
    return "text"


def profile_column(series: pd.Series) -> ColumnFacts:
    row_count = len(series)
    present = series.dropna()
    non_null = len(present)
    sample = present.sample(min(SAMPLE_SIZE, non_null), random_state=0) if non_null else present
    sample_text = sample.astype("string").str.strip()
    unique_count = int(present.astype("string").str.strip().nunique()) if non_null else 0

    numbers = parsing.to_number(sample)
    numeric_rate = float(numbers.notna().mean()) if non_null else 0.0
    dates = parsing.to_datetime(sample)
    date_rate = float(dates.notna().mean()) if non_null else 0.0
    if parsing.is_text(series) and numeric_rate >= 0.9:
        date_rate = 0.0  # plain numbers are not dates

    numeric_all = parsing.to_number(present) if numeric_rate >= 0.5 else None
    stats_source = numeric_all.dropna() if numeric_all is not None else pd.Series(dtype="float64")
    has_stats = not stats_source.empty

    top = present.astype("string").str.strip().value_counts().head(8)
    examples = list(dict.fromkeys(sample_text.tolist()))[:5]

    detection = detectors.combine(
        detectors.detect_from_name(str(series.name)),
        detectors.detect_from_values(sample_text.astype(str), unique_count=unique_count, row_count=row_count),
    )

    return ColumnFacts(
        name=str(series.name),
        storage=_storage(series),
        row_count=row_count,
        non_null=non_null,
        missing_pct=round(100 * (1 - non_null / row_count), 1) if row_count else 0.0,
        unique_count=unique_count,
        unique_ratio=round(unique_count / non_null, 4) if non_null else 0.0,
        numeric_rate=round(numeric_rate, 3),
        date_rate=round(date_rate, 3),
        bool_pair=parsing.bool_values(present),
        is_integer=bool(has_stats and (stats_source % 1 == 0).all()),
        minimum=float(stats_source.min()) if has_stats else None,
        maximum=float(stats_source.max()) if has_stats else None,
        mean=float(stats_source.mean()) if has_stats else None,
        median=float(stats_source.median()) if has_stats else None,
        currency=parsing.currency_symbol(series),
        percent_sign=parsing.has_percent(series),
        avg_length=round(float(sample_text.str.len().mean()), 1) if non_null else 0.0,
        top_values=[(str(k), int(v)) for k, v in top.items()],
        examples=[str(e)[:60] for e in examples],
        detection=detection,
    )


def profile_frame(df: pd.DataFrame) -> list[ColumnFacts]:
    return [profile_column(df[column]) for column in df.columns]
