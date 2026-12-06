"""Smart cleaning: a reversible, plain-language plan of fixes.

The raw upload is never modified. Cleaning is an ordered list of fixes; the
cleaned data is always ``replay(raw, plan)`` over the fixes currently
applied, so undoing a fix is exact by construction.

Each stage detects problems on the output of the stages before it, so the
numbers quoted to the user ("Removed 37 repeated orders") are exact for the
default plan.
"""

from __future__ import annotations

import difflib
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal

import pandas as pd
from pydantic import BaseModel, Field

from app.ai import audit
from app.ai import client as ai
from app.ai.prompts import PRODUCT_SYSTEM, data_block
from app.errors import AppError
from app.pipeline import parsing
from app.pipeline.models import (
    NUMERIC_TYPES,
    ColumnProfile,
    DatasetProfile,
    Role,
    SemanticType,
)
from app.privacy.masking import mask_value

logger = logging.getLogger(__name__)


class FixKind(StrEnum):
    tidy_text = "tidy_text"
    convert_numbers = "convert_numbers"
    standardise_dates = "standardise_dates"
    merge_values = "merge_values"
    remove_duplicates = "remove_duplicates"
    label_missing = "label_missing"
    fill_missing = "fill_missing"
    drop_outliers = "drop_outliers"
    hide_column = "hide_column"


class Fix(BaseModel):
    id: str
    kind: FixKind
    column: str | None = None
    safety: Literal["auto", "proposed"]
    applied: bool
    done_text: str
    question: str
    detail: str
    affected: int
    examples: list[dict[str, str]] = Field(default_factory=list)
    params: dict[str, Any] = Field(default_factory=dict)


class CleaningPlan(BaseModel):
    fixes: list[Fix]
    rows_before: int
    merges_by: Literal["ai", "rules", "none"] = "none"

    def fix(self, fix_id: str) -> Fix | None:
        return next((f for f in self.fixes if f.id == fix_id), None)

    @property
    def hidden_columns(self) -> list[str]:
        return [f.column for f in self.fixes if f.kind == FixKind.hide_column and f.applied and f.column]


# ── Wording helpers ──────────────────────────────────────────────────────────

_TEXT_TYPES = {SemanticType.category, SemanticType.location, SemanticType.boolean}
_FILLABLE = {SemanticType.money, SemanticType.quantity, SemanticType.count, SemanticType.number}
_OUTLIER_TYPES = {SemanticType.money, SemanticType.quantity, SemanticType.count}


def _q(text: str) -> str:
    return f"‘{text}’"


_ROW_NOUN_RE = re.compile(
    r"\bone ((?:[a-z'\u2019-]+ ){0,3}?[a-z'\u2019-]+?)"
    r"(?=[.,;:(]| for | of | with | in | per | at | on | by | from | that | which |$)"
)
_GENERIC_NOUNS = {"line", "item", "entry", "record", "row", "event", "transaction"}


def _plural(word: str) -> str:
    if word.endswith("y") and not word.endswith(("ay", "ey", "oy", "uy")):
        return word[:-1] + "ies"
    if word.endswith(("s", "x", "ch", "sh")):
        return word + "es"
    return word + "s"


def row_nouns(profile: DatasetProfile) -> tuple[str, str]:
    """What one row is, for sentences like "Removed 37 repeated orders"."""
    match = _ROW_NOUN_RE.search(profile.row_meaning.lower())
    if not match:  # only the first "one ..." phrase describes the row
        return "row", "rows"
    phrase = match.group(1).split()
    if any("'" in w or "\u2019" in w for w in phrase):  # "one campaign's results": no clean noun
        return "row", "rows"
    # Participles start a description: "one order placed online" -> "order".
    for i, word in enumerate(phrase):
        if i and word.endswith("ed"):
            phrase = phrase[:i]
            break
    noun = phrase[-1]
    if noun in _GENERIC_NOUNS and len(phrase) > 1 and phrase[-2] not in {"daily", "weekly", "monthly"}:
        modifier = phrase[-2]  # "one order line" -> "order line"
        return f"{modifier} {noun}", f"{modifier} {_plural(noun)}"
    return noun, _plural(noun)


def _count(n: int, singular: str, plural: str) -> str:
    return f"{n:,} {singular if n == 1 else plural}"


def format_value(value: float, column: ColumnProfile) -> str:
    unit = column.unit or ""
    if column.semantic_type == SemanticType.money:
        return f"{unit}{value:,.0f}" if abs(value) >= 100 else f"{unit}{value:,.2f}"
    if column.semantic_type == SemanticType.percent:
        return f"{value:,.1f}%"
    text = f"{value:,.0f}" if float(value).is_integer() or abs(value) >= 100 else f"{value:,.2f}"
    return f"{text} {unit}".strip()


def _example(before: Any, after: Any, column: ColumnProfile | None) -> dict[str, str]:
    def show(value: Any) -> str:
        if value is None or value is pd.NA or (isinstance(value, float) and pd.isna(value)):
            return "(blank)"
        if column is not None and column.sensitivity.is_private:
            return str(mask_value(value, column.semantic_type))
        if isinstance(value, pd.Timestamp):
            return value.strftime("%d %b %Y")
        if isinstance(value, int | float) and not isinstance(value, bool):
            number = float(value)  # plain, so a converted "₹1,109" visibly becomes 1109
            return f"{number:.0f}" if number.is_integer() else f"{number:.2f}"
        return str(value)

    return {"before": show(before), "after": show(after)}


@dataclass
class Context:
    profile: DatasetProfile
    session_id: str | None
    singular: str
    plural: str
    merges_by: str = "none"

    def columns(self, df: pd.DataFrame, types: set[SemanticType]) -> list[ColumnProfile]:
        return [c for c in self.profile.columns if c.semantic_type in types and c.name in df.columns]


# ── Stage 1: tidy text ───────────────────────────────────────────────────────


def _tidy_key(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


def detect_tidy_text(df: pd.DataFrame, ctx: Context) -> list[Fix]:
    fixes = []
    for column in ctx.columns(df, _TEXT_TYPES):
        if column.sensitivity.is_private or not parsing.is_text(df[column.name]):
            continue
        values = df[column.name].dropna().astype(str)
        counts = values.value_counts()
        canonical: dict[str, str] = {}
        best_count: dict[str, int] = {}
        for value, count in counts.items():
            key = _tidy_key(value)
            tidy = re.sub(r"\s+", " ", value).strip()
            if not tidy:
                continue
            # The most common spelling wins, preferring one that needs no trimming.
            score = count * 2 + (1 if tidy == value else 0)
            if key not in canonical or score > best_count[key]:
                canonical[key], best_count[key] = tidy, score
        mapping = {v: canonical[_tidy_key(v)] for v in counts.index if _tidy_key(v) in canonical}
        mapping = {k: v for k, v in mapping.items() if k != v}
        if not mapping:
            continue
        affected = int(values.isin(mapping.keys()).sum())
        examples = [_example(f"“{k}”", v, column) for k, v in list(mapping.items())[:4]]
        label = column.label
        fixes.append(
            Fix(
                id=f"tidy_text:{column.name}",
                kind=FixKind.tidy_text,
                column=column.name,
                safety="auto",
                applied=True,
                done_text=f"Tidied spelling in {_q(label)}",
                question=f"Tidy spelling in {_q(label)}?",
                detail=f"Fixed extra spaces and capital letters in {affected:,} values.",
                affected=affected,
                examples=examples,
                params={"mapping": mapping},
            )
        )
    return fixes


def apply_mapping(df: pd.DataFrame, fix: Fix) -> pd.DataFrame:
    df = df.copy()
    df[fix.column] = df[fix.column].replace(fix.params["mapping"])
    return df


# ── Stage 2: numbers stored as text ──────────────────────────────────────────


def detect_convert_numbers(df: pd.DataFrame, ctx: Context) -> list[Fix]:
    fixes = []
    for column in ctx.columns(df, NUMERIC_TYPES):
        series = df[column.name]
        if not parsing.is_text(series):
            continue
        present = series.dropna().astype(str)
        present = present[present.str.strip() != ""]
        parsed = parsing.to_number(present)
        failed = int(parsed.isna().sum())
        plain = present.str.fullmatch(r"-?\d+(\.\d+)?")
        dirty = present[~plain & parsed.notna()]
        reasons = []
        if dirty.str.contains(r"[₹$€£¥]|rs\.?|inr|usd", case=False, regex=True).any():
            reasons.append(f"{column.unit or 'currency'} signs")
        if dirty.str.contains(",", regex=False).any():
            reasons.append("commas")
        if dirty.str.contains("%", regex=False).any():
            reasons.append("% signs")
        what = " and ".join(reasons) if reasons else "text formatting"
        detail = f"It was stored as text, with {what} in {len(dirty):,} values."
        if failed:
            detail += f" {failed:,} values couldn't be read as numbers and were left blank."
        examples = [
            _example(before, after, column)
            for before, after in zip(dirty.head(3), parsing.to_number(dirty.head(3)), strict=True)
        ]
        fixes.append(
            Fix(
                id=f"convert_numbers:{column.name}",
                kind=FixKind.convert_numbers,
                column=column.name,
                safety="auto",
                applied=True,
                done_text=f"Turned {_q(column.label)} into numbers",
                question=f"Turn {_q(column.label)} into numbers?",
                detail=detail,
                affected=len(present),
                examples=examples,
            )
        )
    return fixes


def apply_convert_numbers(df: pd.DataFrame, fix: Fix) -> pd.DataFrame:
    df = df.copy()
    df[fix.column] = parsing.to_number(df[fix.column])
    return df


# ── Stage 3: dates ───────────────────────────────────────────────────────────

_DATE_STYLES = [
    (re.compile(r"^\d{4}-\d{1,2}-\d{1,2}"), "2024-03-15"),
    (re.compile(r"^\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}"), "15/03/2024"),
    (re.compile(r"^[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4}"), "Mar 15, 2024"),
    (re.compile(r"^\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}"), "15 Mar 2024"),
]


def detect_standardise_dates(df: pd.DataFrame, ctx: Context) -> list[Fix]:
    fixes = []
    for column in ctx.columns(df, {SemanticType.date}):
        series = df[column.name]
        if not parsing.is_text(series):
            continue
        present = series.dropna().astype(str).str.strip()
        present = present[present != ""]
        parsed = parsing.to_datetime(present)
        failed = int(parsed.isna().sum())
        styles = {label for pattern, label in _DATE_STYLES if present.str.match(pattern).any()}
        if len(styles) > 1:
            detail = f"It mixed {len(styles)} date formats ({', '.join(sorted(styles))})."
        else:
            detail = "Dates were stored as text."
        if failed:
            detail += f" {failed:,} values couldn't be read as dates and were left blank."
        samples = present.drop_duplicates().head(40)
        by_style = []
        for pattern, _label in _DATE_STYLES:
            match = samples[samples.str.match(pattern)]
            if not match.empty:
                by_style.append(match.iloc[0])
        examples = [
            _example(v, d, column)
            for v, d in zip(by_style, parsing.to_datetime(pd.Series(by_style, dtype="string")), strict=True)
        ][:3]
        fixes.append(
            Fix(
                id=f"standardise_dates:{column.name}",
                kind=FixKind.standardise_dates,
                column=column.name,
                safety="auto",
                applied=True,
                done_text=f"Read {_q(column.label)} as dates",
                question=f"Read {_q(column.label)} as dates?",
                detail=detail,
                affected=len(present),
                examples=examples,
            )
        )
    return fixes


def apply_standardise_dates(df: pd.DataFrame, fix: Fix) -> pd.DataFrame:
    df = df.copy()
    df[fix.column] = parsing.to_datetime(df[fix.column])
    return df


# ── Stage 4: merge values that mean the same thing ───────────────────────────

_ALIASES = {
    "bombay": "mumbai",
    "bangalore": "bengaluru",
    "calcutta": "kolkata",
    "madras": "chennai",
    "gurgaon": "gurugram",
    "poona": "pune",
    "new delhi": "delhi",
    "nyc": "new york",
    "usa": "united states",
    "us": "united states",
    "uk": "united kingdom",
}


class AIMergeGroup(BaseModel):
    column: str
    canonical: str = Field(description="The value to keep; must be one of the listed values")
    variants: list[str] = Field(description="Other listed values that mean the same thing")


class AIMergeSuggestions(BaseModel):
    groups: list[AIMergeGroup]


_MERGE_INSTRUCTIONS = """\
For each column below, find values that refer to the same real-world thing written differently:
spelling variants, abbreviations, or old and new names (for example "Bombay" and "Mumbai").
Do not group different things, even when they look alike ("Pro" vs "Pro Plus", "North" vs "North East").
The canonical value must be one of the listed values, usually the most common correct spelling.
Return an empty list when nothing should be merged."""


def _merge_candidates(df: pd.DataFrame, ctx: Context) -> dict[str, pd.Series]:
    result = {}
    for column in ctx.columns(df, {SemanticType.category, SemanticType.location}):
        if column.sensitivity.is_private or column.role != Role.dimension:
            continue
        counts = df[column.name].dropna().astype(str).value_counts()
        if 2 <= len(counts) <= 60:
            result[column.name] = counts
    return result


# Column edits rebuild the cleaning plan, and that step isn't counted toward a visitor's daily limits, so cap
# its Claude calls per file; after that the rules suggest merges (one visitor can't drain the spend cap).
MAX_AI_MERGE_CALLS_PER_FILE = 3


def _ai_merges(candidates: dict[str, pd.Series], ctx: Context) -> list[AIMergeGroup]:
    if ctx.session_id and audit.calls_for(ctx.session_id, "cleaning_merges") >= MAX_AI_MERGE_CALLS_PER_FILE:
        raise ai.AIUnavailableError("Merge suggestions for this file have used their AI allowance.")
    payload = {name: {str(v): int(c) for v, c in counts.items()} for name, counts in candidates.items()}
    prompt = "\n\n".join([_MERGE_INSTRUCTIONS, data_block("columns_with_value_counts", payload)])
    answer = ai.generate_structured(
        step="cleaning_merges",
        prompt=prompt,
        schema=AIMergeSuggestions,
        system=PRODUCT_SYSTEM,
        session_id=ctx.session_id,
        max_tokens=6000,
    )
    return answer.groups


def _rule_merges(candidates: dict[str, pd.Series]) -> list[AIMergeGroup]:
    groups = []
    for name, counts in candidates.items():
        values = list(counts.index)
        lowered = {v.casefold(): v for v in values}
        mapping: dict[str, list[str]] = {}
        for value in values:
            target = _ALIASES.get(value.casefold())
            if target and target in lowered:
                mapping.setdefault(lowered[target], []).append(value)
                continue
            # A rare value very close in spelling to a frequent one.
            if counts[value] < 0.1 * counts.iloc[0]:
                frequent = [v for v in values if counts[v] >= 0.1 * counts.iloc[0] and v != value]
                close = difflib.get_close_matches(value, frequent, n=1, cutoff=0.88)
                if close:
                    mapping.setdefault(close[0], []).append(value)
        groups += [AIMergeGroup(column=name, canonical=k, variants=v) for k, v in mapping.items()]
    return groups


def _valid_groups(groups: list[AIMergeGroup], candidates: dict[str, pd.Series]) -> list[AIMergeGroup]:
    valid, used = [], set()
    for group in groups:
        counts = candidates.get(group.column)
        if counts is None or group.canonical not in counts.index:
            continue
        variants = [
            v for v in dict.fromkeys(group.variants)
            if v in counts.index and v != group.canonical and (group.column, v) not in used
        ]  # fmt: skip
        if (group.column, group.canonical) in used or not variants:
            continue
        used.update((group.column, v) for v in [*variants, group.canonical])
        valid.append(AIMergeGroup(column=group.column, canonical=group.canonical, variants=variants))
    return valid


def detect_merge_values(df: pd.DataFrame, ctx: Context) -> list[Fix]:
    candidates = _merge_candidates(df, ctx)
    if not candidates:
        return []
    try:
        groups = _ai_merges(candidates, ctx)
        ctx.merges_by = "ai"
    except ai.AIUnavailableError as exc:
        logger.warning("Merge suggestions fell back to rules: %s", exc.message)
        groups = _rule_merges(candidates)
        ctx.merges_by = "rules"
    fixes = []
    for group in _valid_groups(groups, candidates):
        column = ctx.profile.column(group.column)
        counts = candidates[group.column]
        affected = int(sum(counts[v] for v in group.variants))
        names = ", ".join(_q(v) for v in group.variants)
        noun = column.label.lower()
        fixes.append(
            Fix(
                id=f"merge_values:{group.column}:{group.canonical}",
                kind=FixKind.merge_values,
                column=group.column,
                safety="proposed",
                applied=False,
                done_text=f"Merged {names} into {_q(group.canonical)}",
                question=f"{names} and {_q(group.canonical)} look like the same {noun}. Merge them?",
                detail=f"Affects {_count(affected, ctx.singular, ctx.plural)} in {_q(column.label)}.",
                affected=affected,
                examples=[_example(v, group.canonical, column) for v in group.variants[:4]],
                params={"mapping": {v: group.canonical for v in group.variants}},
            )
        )
    return fixes


# ── Stage 5: duplicates ──────────────────────────────────────────────────────

MIN_COLUMNS_FOR_AUTO_DEDUP = 3


def detect_remove_duplicates(df: pd.DataFrame, ctx: Context) -> list[Fix]:
    count = int(df.duplicated().sum())
    if not count:
        return []
    things = _count(count, f"repeated {ctx.singular}", f"repeated {ctx.plural}")
    # With only one or two columns, identical rows are often genuine (two sales in the same city), so ask.
    sure = df.shape[1] >= MIN_COLUMNS_FOR_AUTO_DEDUP
    return [
        Fix(
            id="remove_duplicates",
            kind=FixKind.remove_duplicates,
            safety="auto" if sure else "proposed",
            applied=sure,
            done_text=f"Removed {things}",
            question=f"Remove {things}?",
            detail=(
                "These rows were exact copies of other rows, so they would have been counted twice."
                if sure
                else "These rows are identical, but with so few columns they may be real repeats. "
                "Remove them only if each row should be unique."
            ),
            affected=count,
        )
    ]


def apply_remove_duplicates(df: pd.DataFrame, fix: Fix) -> pd.DataFrame:
    return df.drop_duplicates().reset_index(drop=True)


# ── Stage 6-7: missing values ────────────────────────────────────────────────


def _blank_mask(series: pd.Series) -> pd.Series:
    mask = series.isna()
    if parsing.is_text(series):
        mask |= series.astype("string").str.strip().fillna("") == ""
    return mask


def detect_label_missing(df: pd.DataFrame, ctx: Context) -> list[Fix]:
    fixes = []
    for column in ctx.columns(df, {SemanticType.category, SemanticType.location}):
        if column.sensitivity.is_private or column.role != Role.dimension:
            continue
        blanks = int(_blank_mask(df[column.name]).sum())
        if not blanks or blanks / max(len(df), 1) > 0.6:
            continue
        fixes.append(
            Fix(
                id=f"label_missing:{column.name}",
                kind=FixKind.label_missing,
                column=column.name,
                safety="auto",
                applied=True,
                done_text=f"Marked {blanks:,} blank {_q(column.label)} values as {_q('Unknown')}",
                question=f"Mark {blanks:,} blank {_q(column.label)} values as {_q('Unknown')}?",
                detail="Blank groups are kept and shown as 'Unknown' instead of being dropped.",
                affected=blanks,
                examples=[_example(None, "Unknown", column)],
            )
        )
    return fixes


def apply_label_missing(df: pd.DataFrame, fix: Fix) -> pd.DataFrame:
    df = df.copy()
    mask = _blank_mask(df[fix.column])
    df[fix.column] = df[fix.column].astype("string").mask(mask, "Unknown")
    return df


def detect_fill_missing(df: pd.DataFrame, ctx: Context) -> list[Fix]:
    fixes = []
    for column in ctx.columns(df, _FILLABLE):
        if column.role != Role.metric:
            continue
        values = parsing.to_number(df[column.name])
        blanks = int(values.isna().sum())
        if not blanks or blanks / max(len(df), 1) > 0.6 or values.notna().sum() < 5:
            continue
        typical = float(values.median())
        shown = format_value(typical, column)
        if column.sensitivity.is_private:
            shown = "the typical value"
        things = _count(blanks, ctx.singular, ctx.plural)
        fixes.append(
            Fix(
                id=f"fill_missing:{column.name}",
                kind=FixKind.fill_missing,
                column=column.name,
                safety="proposed",
                applied=False,
                done_text=f"Filled {blanks:,} blank {_q(column.label)} values with {shown}",
                question=(
                    f"{things} {'has' if blanks == 1 else 'have'} no {column.label.lower()}. "
                    f"Fill {'it' if blanks == 1 else 'them'} with the typical value ({shown})?"
                ),
                detail="Leaving them blank is also fine: blanks are simply skipped in totals and averages.",
                affected=blanks,
                examples=[_example(None, typical, column)],
                params={"value": typical},
            )
        )
    return fixes


def apply_fill_missing(df: pd.DataFrame, fix: Fix) -> pd.DataFrame:
    df = df.copy()
    df[fix.column] = parsing.to_number(df[fix.column]).fillna(fix.params["value"])
    return df


# ── Stage 8: extreme values ──────────────────────────────────────────────────


def detect_drop_outliers(df: pd.DataFrame, ctx: Context) -> list[Fix]:
    fixes = []
    for column in ctx.columns(df, _OUTLIER_TYPES):
        if column.role != Role.metric:
            continue
        values = parsing.to_number(df[column.name]).dropna()
        if len(values) < 50:
            continue
        q1, median, q3 = values.quantile([0.25, 0.5, 0.75])
        if median <= 0:
            continue
        threshold = float(max(q3 + 3 * (q3 - q1), 10 * median))
        extreme = values[values > threshold]
        if extreme.empty or len(extreme) > 0.01 * len(values):
            continue
        # Only values that sit clearly apart from everything else (typos such as
        # an extra zero), not the natural long tail of real business data.
        if extreme.min() < 1.5 * values[values <= threshold].max():
            continue
        times = int(extreme.min() / median)
        n = len(extreme)
        things = _count(n, ctx.singular, ctx.plural)
        verb, them = ("has", "it") if n == 1 else ("have", "them")
        shown = format_value(threshold, column) if not column.sensitivity.is_private else "the usual range"
        fixes.append(
            Fix(
                id=f"drop_outliers:{column.name}",
                kind=FixKind.drop_outliers,
                column=column.name,
                safety="proposed",
                applied=False,
                done_text=f"Left out {things} with unusually high {column.label.lower()}",
                question=(
                    f"{things} {verb} an unusually high {column.label.lower()}, over {times}× the "
                    f"typical value (above {shown}). Leave {them} out of the analysis?"
                ),
                detail="This could be a data-entry mistake, or a genuinely big value. Keep it if it's real.",
                affected=len(extreme),
                examples=[_example(v, "left out", column) for v in extreme.sort_values().tail(3)],
                params={"threshold": threshold},
            )
        )
    return fixes


def apply_drop_outliers(df: pd.DataFrame, fix: Fix) -> pd.DataFrame:
    values = parsing.to_number(df[fix.column])
    return df[~(values > fix.params["threshold"])].reset_index(drop=True)


# ── Stage 9: mostly empty columns ────────────────────────────────────────────


def detect_hide_column(df: pd.DataFrame, ctx: Context) -> list[Fix]:
    fixes = []
    for column in ctx.profile.columns:
        if column.name not in df.columns or column.role == Role.identifier or column.is_main_metric:
            continue
        share = float(_blank_mask(df[column.name]).mean()) if len(df) else 0.0
        if share <= 0.6:
            continue
        pct = round(share * 100)
        fixes.append(
            Fix(
                id=f"hide_column:{column.name}",
                kind=FixKind.hide_column,
                column=column.name,
                safety="proposed",
                applied=False,
                done_text=f"Left {_q(column.label)} out of the analysis ({pct}% empty)",
                question=f"{_q(column.label)} is {pct}% empty. Leave it out of the analysis?",
                detail="With so few values, results for this column wouldn't be reliable.",
                affected=int(share * len(df)),
            )
        )
    return fixes


def _no_change(df: pd.DataFrame, fix: Fix) -> pd.DataFrame:
    return df  # hidden columns stay in the data; the analysis skips them


# ── Plan building and replay ─────────────────────────────────────────────────

Detector = Callable[[pd.DataFrame, Context], list[Fix]]
Applier = Callable[[pd.DataFrame, Fix], pd.DataFrame]

STAGES: list[tuple[FixKind, Detector, Applier]] = [
    (FixKind.tidy_text, detect_tidy_text, apply_mapping),
    (FixKind.convert_numbers, detect_convert_numbers, apply_convert_numbers),
    (FixKind.standardise_dates, detect_standardise_dates, apply_standardise_dates),
    (FixKind.merge_values, detect_merge_values, apply_mapping),
    (FixKind.remove_duplicates, detect_remove_duplicates, apply_remove_duplicates),
    (FixKind.label_missing, detect_label_missing, apply_label_missing),
    (FixKind.fill_missing, detect_fill_missing, apply_fill_missing),
    (FixKind.drop_outliers, detect_drop_outliers, apply_drop_outliers),
    (FixKind.hide_column, detect_hide_column, _no_change),
]
_APPLIERS: dict[FixKind, Applier] = {kind: applier for kind, _, applier in STAGES}


def apply_fix(df: pd.DataFrame, fix: Fix) -> pd.DataFrame:
    """Apply one fix to a frame, whether or not it is switched on (to measure what it would change)."""
    return _APPLIERS[fix.kind](df, fix)


def build_plan(raw: pd.DataFrame, profile: DatasetProfile, *, session_id: str | None = None) -> CleaningPlan:
    singular, plural = row_nouns(profile)
    ctx = Context(profile=profile, session_id=session_id, singular=singular, plural=plural)
    df = raw.copy()
    fixes: list[Fix] = []
    for _kind, detect, apply in STAGES:
        for fix in detect(df, ctx):
            fixes.append(fix)
            if fix.applied:
                df = apply(df, fix)
    return CleaningPlan(fixes=fixes, rows_before=len(raw), merges_by=ctx.merges_by)


def replay(raw: pd.DataFrame, plan: CleaningPlan) -> pd.DataFrame:
    df = raw.copy()
    for fix in plan.fixes:  # fixes are stored in stage order
        if fix.applied:
            df = _APPLIERS[fix.kind](df, fix)
    return df


class UnknownFix(AppError):
    def __init__(self) -> None:
        super().__init__("not_found", "We couldn't find that fix.", 404)


def set_applied(plan: CleaningPlan, fix_id: str, applied: bool) -> CleaningPlan:
    if plan.fix(fix_id) is None:
        raise UnknownFix()
    fixes = [f.model_copy(update={"applied": applied}) if f.id == fix_id else f for f in plan.fixes]
    return plan.model_copy(update={"fixes": fixes})


def change_log(plan: CleaningPlan, filename: str) -> str:
    lines = [f"Changes made to {filename}", ""]
    for fix in plan.fixes:
        if fix.applied:
            lines.append(f"- {fix.done_text}. {fix.detail}")
    skipped = [f for f in plan.fixes if not f.applied]
    if skipped:
        lines += ["", "Suggested but not applied:"]
        lines += [f"- {f.question}" for f in skipped]
    if len(lines) == 2:
        lines.append("No changes were needed.")
    return "\n".join(lines) + "\n"
