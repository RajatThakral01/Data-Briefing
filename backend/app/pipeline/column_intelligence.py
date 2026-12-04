"""Column Intelligence: what every column means, how to use it, how private it is.

Three layers, each able to stand alone:

1. ``rule_column`` / ``rule_profile`` — code heuristics over profiler facts.
   Always available; used as the fallback when Claude is unavailable.
2. ``ask_claude`` — one structured call that labels the dataset and its
   columns from privacy-safe facts only (no private values, no private stats).
3. ``merge`` — combines the two: Claude's understanding wins where it is
   possible given the data, code facts win where Claude's answer is impossible,
   and sensitivity can only be raised above the code floor, never lowered.
"""

from __future__ import annotations

import logging
import re
from pathlib import PurePath

import pandas as pd

from app.ai import client as ai
from app.ai.prompts import PRODUCT_SYSTEM, data_block
from app.errors import AppError
from app.pipeline.models import (
    NUMERIC_TYPES,
    PERSONAL_TYPES,
    Aggregation,
    AIColumnLabel,
    AIDatasetUnderstanding,
    ColumnProfile,
    ColumnStats,
    DatasetProfile,
    Domain,
    Role,
    SemanticType,
    Sensitivity,
)
from app.pipeline.profiler import ColumnFacts, profile_frame
from app.privacy import detectors
from app.privacy.masking import mask_value

logger = logging.getLogger(__name__)

# ── Vocabulary used by the rules ─────────────────────────────────────────────

_OUTCOME_WORDS = {
    "churn", "churned", "attrition", "left", "returned", "return", "converted", "conversion",
    "cancelled", "canceled", "defaulted", "default", "fraud", "won", "lost", "renewed",
    "success", "failed", "late", "delayed", "resigned", "exited",
}  # fmt: skip
# Outcomes important enough to be the dataset's headline metric.
_HEADLINE_OUTCOMES = {
    "churn", "churned", "attrition", "resigned", "exited", "defaulted", "default", "fraud",
    "cancelled", "canceled", "renewed",
}  # fmt: skip
_MONEY_WORDS = {
    "revenue", "sales", "price", "cost", "costs", "spend", "amount", "mrr", "arr", "salary",
    "income", "profit", "fee", "fees", "charges", "charge", "budget", "payment", "gmv", "ltv",
    "aov", "value", "wage", "pay", "earnings", "expense", "expenses", "inr", "usd", "eur", "gbp",
}  # fmt: skip
_AVERAGE_MONEY_WORDS = {"price", "salary", "wage", "rate", "avg", "average", "aov", "per"}
_SCORE_WORDS = {"rating", "score", "nps", "satisfaction", "csat", "stars", "sentiment"}
_COUNT_WORDS = {
    "count", "tickets", "clicks", "impressions", "leads", "conversions", "orders", "visits",
    "sessions", "seats", "employees", "users", "customers", "transactions", "calls", "views",
    "downloads", "signups", "installs",
}  # fmt: skip
_QUANTITY_WORDS = {"quantity", "qty", "units", "volume", "weight", "stock", "inventory"}
_PERCENT_WORDS = {"percent", "percentage", "pct", "ratio", "share"}
_ID_WORDS = {"id", "code", "sku", "ref", "reference", "invoice", "uuid", "key", "no", "number"}
_LOCATION_WORDS = {
    "city", "state", "country", "region", "location", "zone", "area", "territory", "branch",
    "pincode", "zip", "postcode", "district", "province", "market",
}  # fmt: skip
_CODED_CATEGORY_WORDS = {"type", "level", "grade", "tier", "class", "group", "segment", "code"}
_UNIT_WORDS = {
    "km": "km", "kg": "kg", "hours": "hours", "hrs": "hours", "days": "days", "months": "months",
    "minutes": "minutes", "mins": "minutes", "years": "years", "miles": "miles",
}  # fmt: skip
_NAME_CURRENCY = {"inr": "₹", "rs": "₹", "usd": "$", "eur": "€", "gbp": "£"}

_DOMAIN_KEYWORDS: list[tuple[Domain, set[str]]] = [
    (Domain.hr, {"attrition", "employee", "salary", "department", "hire", "promotion", "manager"}),
    (Domain.saas, {"churn", "churned", "mrr", "arr", "subscription", "plan", "seats", "tenure"}),
    (Domain.marketing, {"campaign", "impressions", "clicks", "ctr", "leads", "spend", "audience"}),
    (Domain.retail, {"order", "product", "category", "quantity", "price", "sku", "store"}),
    (Domain.finance, {"invoice", "expense", "budget", "account", "ledger", "transaction"}),
    (Domain.logistics, {"shipment", "delivery", "warehouse", "carrier", "freight"}),
    (Domain.sales, {"deal", "pipeline", "opportunity", "quota", "stage"}),
]


def _tokens(name: str) -> set[str]:
    return {t for t in re.split(r"[^a-z0-9%]+", name.lower()) if t}


def _humanize(name: str) -> str:
    label = re.sub(r"\s*\([^)]*\)", "", name).replace("_", " ").strip() or name
    return label[:1].upper() + label[1:] if label.islower() else label


def _name_currency(name: str) -> str | None:
    for token in _tokens(name):
        if token in _NAME_CURRENCY:
            return _NAME_CURRENCY[token]
    for symbol in ("₹", "$", "€", "£"):
        if symbol in name:
            return symbol
    return None


def _name_unit(name: str) -> str | None:
    for token in _tokens(name):
        if token in _UNIT_WORDS:
            return _UNIT_WORDS[token]
    return None


# ── Layer 1: rules ───────────────────────────────────────────────────────────


def _rule_type(f: ColumnFacts) -> tuple[SemanticType, Role]:
    tokens = _tokens(f.name)
    if f.detection.kind is not None:
        return f.detection.kind, Role.identifier
    if f.detection.sensitivity.is_private and not (f.is_numeric or f.is_date):
        if "name" in tokens:
            return SemanticType.person_name, Role.identifier
        if tokens & {"email", "mail"}:
            return SemanticType.email, Role.identifier
        if tokens & {"phone", "mobile", "cell"}:
            return SemanticType.phone, Role.identifier
        if tokens & {"address", "street"}:
            return SemanticType.address, Role.identifier
    if f.bool_pair is not None:
        role = Role.metric if tokens & _OUTCOME_WORDS else Role.dimension
        return SemanticType.boolean, role
    if f.storage == "datetime" or f.is_date:
        return SemanticType.date, Role.time
    if f.is_numeric:
        if tokens & _ID_WORDS and f.unique_ratio >= 0.9 and f.is_integer:
            return SemanticType.identifier, Role.identifier
        if f.is_integer and f.unique_count <= 12 and tokens & _CODED_CATEGORY_WORDS:
            return SemanticType.category, Role.dimension
        if f.percent_sign or "%" in f.name or tokens & _PERCENT_WORDS:
            return SemanticType.percent, Role.metric
        if f.currency or _name_currency(f.name) or tokens & _MONEY_WORDS:
            return SemanticType.money, Role.metric
        if tokens & _SCORE_WORDS or re.search(r"\(\s*\d\s*-\s*(5|10)\s*\)", f.name):
            return SemanticType.score, Role.metric
        if tokens & _QUANTITY_WORDS:
            return SemanticType.quantity, Role.metric
        if f.is_integer and tokens & _COUNT_WORDS:
            return SemanticType.count, Role.metric
        return SemanticType.number, Role.metric
    # Text
    if (tokens & _ID_WORDS and f.unique_ratio >= 0.5) or (
        f.unique_ratio >= 0.95 and f.avg_length <= 30 and f.non_null >= 20
    ):
        return SemanticType.identifier, Role.identifier
    if tokens & _LOCATION_WORDS:
        return SemanticType.location, Role.dimension
    if f.avg_length > 60 or (f.unique_ratio > 0.5 and f.unique_count > 100):
        return SemanticType.text, Role.ignore
    return SemanticType.category, Role.dimension


def default_aggregation(semantic_type: SemanticType, role: Role, name: str = "") -> Aggregation:
    if role == Role.identifier:
        return Aggregation.count_distinct
    if role != Role.metric:
        return Aggregation.none
    if semantic_type == SemanticType.boolean:
        return Aggregation.rate
    if semantic_type in (SemanticType.percent, SemanticType.score, SemanticType.number):
        return Aggregation.average
    if semantic_type == SemanticType.money and _tokens(name) & _AVERAGE_MONEY_WORDS:
        return Aggregation.average
    return Aggregation.sum


def allowed_aggregations(semantic_type: SemanticType, role: Role) -> set[Aggregation]:
    if role == Role.identifier:
        return {Aggregation.count_distinct}
    if role != Role.metric:
        return {Aggregation.none}
    if semantic_type == SemanticType.boolean:
        return {Aggregation.rate}
    return {Aggregation.sum, Aggregation.average}


def _stats(f: ColumnFacts, semantic_type: SemanticType, sensitivity: Sensitivity) -> ColumnStats:
    examples = f.examples[:3]
    if sensitivity.is_private:
        examples = [str(mask_value(e, semantic_type)) for e in examples]
    return ColumnStats(missing_pct=f.missing_pct, unique_count=f.unique_count, examples=examples)


def _rule_sensitivity(f: ColumnFacts, semantic_type: SemanticType, role: Role) -> tuple[Sensitivity, str]:
    if f.detection.sensitivity != Sensitivity.public:
        return f.detection.sensitivity, f.detection.reason
    if semantic_type in PERSONAL_TYPES:
        return Sensitivity.personal, "Identifies individual people"
    if role == Role.metric and semantic_type == SemanticType.money:
        return Sensitivity.internal, "Business financials"
    return Sensitivity.public, ""


def _unit(f: ColumnFacts, semantic_type: SemanticType, dataset_currency: str | None) -> str | None:
    if semantic_type == SemanticType.money:
        return f.currency or _name_currency(f.name) or dataset_currency
    if semantic_type == SemanticType.percent:
        return "%"
    return _name_unit(f.name)


def _describe(semantic_type: SemanticType, role: Role, label: str) -> str:
    phrases = {
        SemanticType.money: "An amount of money",
        SemanticType.percent: "A percentage",
        SemanticType.count: "A count",
        SemanticType.quantity: "A quantity",
        SemanticType.number: "A measurement",
        SemanticType.score: "A rating or score",
        SemanticType.date: "A date",
        SemanticType.boolean: "A yes/no value",
        SemanticType.location: "A place",
        SemanticType.identifier: "A reference code for each record",
        SemanticType.text: "Free text",
        SemanticType.email: "Email addresses",
        SemanticType.phone: "Phone numbers",
        SemanticType.person_name: "People's names",
        SemanticType.address: "Addresses",
        SemanticType.government_id: "Government ID numbers",
    }
    if semantic_type == SemanticType.category:
        return f"Groups records by {label.lower()}."
    return f"{phrases[semantic_type]}: {label.lower()}."


def rule_column(f: ColumnFacts, dataset_currency: str | None = None) -> ColumnProfile:
    semantic_type, role = _rule_type(f)
    sensitivity, reason = _rule_sensitivity(f, semantic_type, role)
    label = _humanize(f.name)
    return ColumnProfile(
        name=f.name,
        label=label,
        description=_describe(semantic_type, role, label),
        semantic_type=semantic_type,
        role=role,
        sensitivity=sensitivity,
        sensitivity_reason=reason,
        aggregation=default_aggregation(semantic_type, role, f.name),
        unit=_unit(f, semantic_type, dataset_currency),
        positive_value=f.bool_pair[0] if f.bool_pair and semantic_type == SemanticType.boolean else None,
        stats=_stats(f, semantic_type, sensitivity),
    )


def _dataset_currency(facts: list[ColumnFacts]) -> str | None:
    found = [f.currency or _name_currency(f.name) for f in facts]
    found = [c for c in found if c]
    return max(set(found), key=found.count) if found else None


def choose_main_metric(columns: list[ColumnProfile]) -> str | None:
    metrics = [c for c in columns if c.role == Role.metric]
    for c in metrics:
        if c.semantic_type == SemanticType.boolean and _tokens(c.name) & _HEADLINE_OUTCOMES:
            return c.name
    preferred = {"revenue", "sales", "gmv", "amount", "profit", "mrr", "arr"}
    for c in metrics:
        if c.semantic_type == SemanticType.money and _tokens(c.name) & preferred:
            return c.name
    for wanted in (SemanticType.money, SemanticType.count, SemanticType.quantity):
        for c in metrics:
            if c.semantic_type == wanted and c.aggregation == Aggregation.sum:
                return c.name
    return metrics[0].name if metrics else None


def _rule_domain(facts: list[ColumnFacts]) -> Domain:
    words: set[str] = set()
    for f in facts:
        words |= _tokens(f.name)
    scores = [(len(words & keys), domain) for domain, keys in _DOMAIN_KEYWORDS]
    best = max(scores, key=lambda s: s[0])
    return best[1] if best[0] >= 2 else Domain.generic


def rule_profile(facts: list[ColumnFacts], filename: str) -> DatasetProfile:
    currency = _dataset_currency(facts)
    columns = [rule_column(f, currency) for f in facts]
    main = choose_main_metric(columns)
    for c in columns:
        c.is_main_metric = c.name == main
    title = _humanize(PurePath(filename).stem.replace("-", " ").replace("_", " ")).capitalize()
    return DatasetProfile(
        domain=_rule_domain(facts),
        title=title[:60] or "Your data",
        summary=f"{facts[0].row_count:,} rows and {len(facts)} columns." if facts else "",
        row_meaning="Each row is one record.",
        main_metric=main,
        generated_by="rules",
        columns=columns,
    )


# ── Layer 2: Claude ──────────────────────────────────────────────────────────

_INSTRUCTIONS = """\
Understand this spreadsheet for a non-technical business user. Return every column exactly once,
using the exact column name given.

Definitions:
- role: "metric" = a number to total or average, or a yes/no outcome measured as a rate (e.g. churned);
  "dimension" = a grouping such as city, plan or channel; "time" = a date used for trends;
  "identifier" = record IDs and anything identifying a person (names, emails, phones);
  "ignore" = free text or columns with no analytical use.
- aggregation: metrics use "sum" (revenue, units, clicks) or "average" (prices, ratings, percentages,
  ages, durations); yes/no metrics use "rate"; identifiers use "count_distinct"; everything else "none".
- sensitivity: "public" = harmless business attributes; "internal" = business financials and
  performance; "personal" = identifies or contacts a person (name, email, phone, address, birth date);
  "highly_sensitive" = government IDs, payment data, individual pay, health, religion, ethnicity.
- main_metric: the one column the business most wants to improve or watch: an outcome like churn or
  attrition if present, otherwise revenue or sales, otherwise the most important total.
- Labels: short, plain business words a shop owner would use. Descriptions: one plain sentence.
Columns marked "values withheld" are private: judge them from the name and facts only."""


def _looks_personal(value: str) -> bool:
    value = value.strip()
    return bool(
        detectors.EMAIL_RE.match(value)
        or detectors.PAN_RE.match(value)
        or detectors.SSN_RE.match(value)
        or detectors.AADHAAR_RE.match(value)
        or detectors.looks_like_phone(value)
        or (detectors.CARD_RE.match(value) and detectors.luhn_ok(value))
    )


def prompt_safe_facts(facts: list[ColumnFacts]) -> list[dict]:
    """Facts that may be sent to Claude: no values or stats from private columns."""
    safe = []
    for f in facts:
        entry: dict = {
            "name": f.name,
            "stored_as": f.storage,
            "missing_pct": f.missing_pct,
            "unique_values": f.unique_count,
            "share_numeric": f.numeric_rate,
            "share_dates": f.date_rate,
        }
        if f.detection.sensitivity.is_private:
            entry["values withheld"] = f"private: {f.detection.reason.lower()}"
            safe.append(entry)
            continue
        if f.currency:
            entry["currency_seen"] = f.currency
        if f.bool_pair:
            entry["yes_no_values"] = list(f.bool_pair)
        if f.is_numeric and f.minimum is not None:
            entry["min"], entry["median"], entry["max"] = (
                round(f.minimum, 2),
                round(f.median or 0, 2),
                round(f.maximum or 0, 2),
            )
        candidates = [v for v, _ in f.top_values][:8] if f.unique_count <= 20 else f.examples
        examples = [detectors.redact_text(e)[:40] for e in candidates if not _looks_personal(e)]
        entry["examples"] = examples
        safe.append(entry)
    return safe


def ask_claude(facts: list[ColumnFacts], *, filename: str, session_id: str | None) -> AIDatasetUnderstanding:
    row_count = facts[0].row_count if facts else 0
    prompt = "\n\n".join(
        [
            _INSTRUCTIONS,
            data_block("file_name", PurePath(filename).name),
            data_block("row_count", str(row_count)),
            data_block("columns", prompt_safe_facts(facts)),
        ]
    )
    return ai.generate_structured(
        step="column_intelligence",
        prompt=prompt,
        schema=AIDatasetUnderstanding,
        system=PRODUCT_SYSTEM,
        session_id=session_id,
        max_tokens=12000,
    )


# ── Layer 3: merge and validate ──────────────────────────────────────────────


def _type_possible(semantic_type: SemanticType, f: ColumnFacts) -> bool:
    if f.detection.kind is not None:
        return semantic_type == f.detection.kind
    if semantic_type in NUMERIC_TYPES:
        return f.is_numeric
    if semantic_type == SemanticType.date:
        return f.is_date or f.storage == "datetime"
    if semantic_type == SemanticType.boolean:
        return f.bool_pair is not None or f.unique_count == 2
    return True


def _role_possible(role: Role, semantic_type: SemanticType) -> bool:
    if semantic_type in PERSONAL_TYPES:
        return role in (Role.identifier, Role.ignore)
    if role == Role.metric:
        return semantic_type in NUMERIC_TYPES or semantic_type == SemanticType.boolean
    if role == Role.time:
        return semantic_type == SemanticType.date
    return True


def merge_column(f: ColumnFacts, label: AIColumnLabel | None, dataset_currency: str | None) -> ColumnProfile:
    rule = rule_column(f, dataset_currency)
    if label is None:
        return rule

    semantic_type = label.semantic_type if _type_possible(label.semantic_type, f) else rule.semantic_type
    role = label.role if _role_possible(label.role, semantic_type) else rule.role
    if not _role_possible(role, semantic_type):
        role = Role.identifier if semantic_type in PERSONAL_TYPES else Role.dimension

    aggregation = label.aggregation
    if aggregation not in allowed_aggregations(semantic_type, role):
        aggregation = default_aggregation(semantic_type, role, f.name)

    # Sensitivity: the AI can raise it above the code floor, never lower it.
    sensitivity, reason = rule.sensitivity, rule.sensitivity_reason
    if semantic_type in PERSONAL_TYPES and sensitivity.rank < Sensitivity.personal.rank:
        sensitivity, reason = Sensitivity.personal, "Identifies individual people"
    if label.sensitivity.rank > sensitivity.rank:
        sensitivity = label.sensitivity
        reason = {
            Sensitivity.internal: "Business financials or performance",
            Sensitivity.personal: "Identifies individual people",
            Sensitivity.highly_sensitive: "Highly sensitive personal information",
        }.get(sensitivity, reason)

    unit = _unit(f, semantic_type, dataset_currency) or (label.unit or None)
    if semantic_type == SemanticType.money and f.currency:
        unit = f.currency

    return ColumnProfile(
        name=f.name,
        label=label.label.strip()[:60] or rule.label,
        description=label.description.strip()[:240] or rule.description,
        semantic_type=semantic_type,
        role=role,
        sensitivity=sensitivity,
        sensitivity_reason=reason,
        aggregation=aggregation,
        unit=unit,
        positive_value=f.bool_pair[0] if f.bool_pair and semantic_type == SemanticType.boolean else None,
        synonyms=[s.strip().lower() for s in label.synonyms if s.strip()][:6],
        stats=_stats(f, semantic_type, sensitivity),
    )


def merge(facts: list[ColumnFacts], understanding: AIDatasetUnderstanding) -> DatasetProfile:
    by_name = {c.name: c for c in understanding.columns}
    currency = _dataset_currency(facts)
    columns = [merge_column(f, by_name.get(f.name), currency) for f in facts]
    names = {c.name: c for c in columns}
    main = understanding.main_metric
    if main not in names or names[main].role != Role.metric:
        main = choose_main_metric(columns)
    for c in columns:
        c.is_main_metric = c.name == main
    return DatasetProfile(
        domain=understanding.domain,
        title=understanding.title.strip()[:60],
        summary=understanding.summary.strip()[:300],
        row_meaning=understanding.row_meaning.strip()[:120],
        main_metric=main,
        generated_by="ai",
        columns=columns,
    )


def build_profile(df: pd.DataFrame, *, filename: str, session_id: str | None = None) -> DatasetProfile:
    facts = profile_frame(df)
    try:
        understanding = ask_claude(facts, filename=filename, session_id=session_id)
    except ai.AIUnavailableError as exc:
        logger.warning("Column Intelligence fell back to rules: %s", exc.message)
        return rule_profile(facts, filename)
    return merge(facts, understanding)


# ── User edits ───────────────────────────────────────────────────────────────


class InvalidEdit(AppError):
    def __init__(self, message: str) -> None:
        super().__init__("invalid_edit", message, 400)


def apply_edit(profile: DatasetProfile, column_name: str, changes: dict) -> DatasetProfile:
    column = profile.column(column_name)
    if column is None:
        raise InvalidEdit("That column isn't in this file.")
    updated = column.model_copy(deep=True)

    if "label" in changes:
        text = str(changes["label"]).strip()
        if not text:
            raise InvalidEdit("A column name can't be empty.")
        updated.label = text[:60]
    if "description" in changes:
        updated.description = str(changes["description"]).strip()[:240]
    if "semantic_type" in changes:
        updated.semantic_type = SemanticType(changes["semantic_type"])
    if "role" in changes:
        updated.role = Role(changes["role"])
    if "sensitivity" in changes:
        updated.sensitivity = Sensitivity(changes["sensitivity"])
        updated.sensitivity_reason = "Set by you"

    if not _role_possible(updated.role, updated.semantic_type):
        if updated.role == Role.metric:
            raise InvalidEdit("This column doesn't hold numbers, so it can't be totalled.")
        if updated.role == Role.time:
            raise InvalidEdit("Only date columns can be used for trends over time.")
        raise InvalidEdit("Personal details can only be used as identifiers.")

    if "aggregation" in changes:
        updated.aggregation = Aggregation(changes["aggregation"])
    if updated.aggregation not in allowed_aggregations(updated.semantic_type, updated.role):
        if "aggregation" in changes:
            raise InvalidEdit("That way of totalling doesn't fit this column.")
        updated.aggregation = default_aggregation(updated.semantic_type, updated.role, updated.name)

    updated.user_edited = sorted(set(updated.user_edited) | (set(changes) - {"is_main_metric"}))

    columns = [updated if c.name == column_name else c for c in profile.columns]
    main = profile.main_metric
    if changes.get("is_main_metric") is True:
        if updated.role != Role.metric:
            raise InvalidEdit("Only a number or yes/no outcome can be the main metric.")
        main = column_name
    elif changes.get("is_main_metric") is False and main == column_name:
        main = None
    if main == column_name and updated.role != Role.metric:
        main = None
    if main is None:
        candidates = [c for c in columns if c.name != column_name] if "is_main_metric" in changes else columns
        main = choose_main_metric(candidates)
    for c in columns:
        c.is_main_metric = c.name == main
    return profile.model_copy(update={"columns": columns, "main_metric": main})
