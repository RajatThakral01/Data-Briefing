"""Turning messy spreadsheet text into numbers, dates and yes/no values.

Shared by profiling (to measure how parseable a column is) and cleaning (to
actually convert it), so both always agree.
"""

from __future__ import annotations

import re
import warnings

import pandas as pd

CURRENCY_SYMBOLS = {"₹": "₹", "$": "$", "€": "€", "£": "£", "¥": "¥", "rs": "₹", "inr": "₹", "usd": "$"}
_CURRENCY_RE = re.compile(r"(₹|\$|€|£|¥|\brs\.?|\binr\b|\busd\b)", re.IGNORECASE)
_NUMBER_JUNK_RE = re.compile(r"(₹|\$|€|£|¥|\brs\.?|\binr\b|\busd\b|,|%)", re.IGNORECASE)
_HAS_DATE_SHAPE_RE = re.compile(
    r"(?:\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4})|(?:[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4})"
    r"|(?:\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})"
)
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{1,2}-\d{1,2}")
_SLASH_DATE_RE = re.compile(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})")

TRUE_WORDS = {"yes", "y", "true", "t", "1"}
FALSE_WORDS = {"no", "n", "false", "f", "0"}


def is_text(series: pd.Series) -> bool:
    return series.dtype == object or pd.api.types.is_string_dtype(series.dtype)


def to_number(series: pd.Series) -> pd.Series:
    """Parse numbers written as text: '₹1,200', '45%', ' Rs. 300 ', '(250)'."""
    if pd.api.types.is_bool_dtype(series.dtype):
        return series.astype("float64")
    if pd.api.types.is_numeric_dtype(series.dtype):
        return series.astype("float64")
    text = series.astype("string").str.strip()
    negative = text.str.match(r"^\(.*\)$", na=False)
    cleaned = text.str.replace(_NUMBER_JUNK_RE, "", regex=True).str.strip().str.strip("()")
    numbers = pd.to_numeric(cleaned.where(cleaned != ""), errors="coerce").astype("float64")
    return numbers.where(~negative, -numbers)


def currency_symbol(series: pd.Series) -> str | None:
    if not is_text(series):
        return None
    found = series.dropna().astype("string").str.extract(_CURRENCY_RE, expand=False).dropna()
    if found.empty:
        return None
    return CURRENCY_SYMBOLS.get(found.str.lower().str.rstrip(".").mode().iloc[0])


def has_percent(series: pd.Series) -> bool:
    if not is_text(series):
        return False
    values = series.dropna().astype("string")
    return bool(len(values)) and values.str.contains("%", regex=False).mean() >= 0.5


def _day_first(values: pd.Series) -> bool:
    parts = values.str.extract(_SLASH_DATE_RE)
    if parts.dropna().empty:
        return True
    first = pd.to_numeric(parts[0], errors="coerce")
    second = pd.to_numeric(parts[1], errors="coerce")
    return not ((second > 12).any() and not (first > 12).any())


def to_datetime(series: pd.Series) -> pd.Series:
    """Parse dates written in mixed formats. Non-text columns are not dates here."""
    if pd.api.types.is_datetime64_any_dtype(series.dtype):
        return series
    if not is_text(series):
        return pd.Series(pd.NaT, index=series.index, dtype="datetime64[ns]")
    text = series.astype("string").str.strip()
    shaped = text.where(text.str.contains(_HAS_DATE_SHAPE_RE, na=False))
    if shaped.dropna().empty:
        return pd.Series(pd.NaT, index=series.index, dtype="datetime64[ns]")
    # ISO dates (2024-03-04) are always year-month-day; the day/month order
    # guess only applies to the other styles (04/03/2024).
    iso = shaped.str.match(_ISO_DATE_RE, na=False)
    other = shaped.where(~iso)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        iso_text = shaped.where(iso)
        parsed_iso = pd.to_datetime(iso_text, format="ISO8601", errors="coerce")
        parsed_iso = parsed_iso.fillna(
            pd.to_datetime(iso_text, format="mixed", dayfirst=False, errors="coerce")
        )
        dayfirst = _day_first(other.dropna())
        parsed_other = pd.to_datetime(other, format="mixed", dayfirst=dayfirst, errors="coerce")
    return parsed_other.where(~iso, parsed_iso).astype("datetime64[ns]")


def bool_values(series: pd.Series) -> tuple[str, str] | None:
    """If the column holds exactly two yes/no-style values, return (positive, negative)."""
    values = series.dropna().astype("string").str.strip()
    distinct = list(dict.fromkeys(values.unique().tolist()))
    if len(distinct) != 2:
        return None
    lowered = [v.lower() for v in distinct]
    if lowered[0] in TRUE_WORDS and lowered[1] in FALSE_WORDS:
        return distinct[0], distinct[1]
    if lowered[1] in TRUE_WORDS and lowered[0] in FALSE_WORDS:
        return distinct[1], distinct[0]
    return None
