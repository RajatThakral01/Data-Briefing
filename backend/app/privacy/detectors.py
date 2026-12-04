"""Detect personal and sensitive data from column names and values.

Code detection sets a *floor*: the AI or the user may raise a column's
sensitivity, but the automatic pipeline never lowers it below what these
checks find. Only an explicit user edit can.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import pandas as pd

from app.pipeline.models import SemanticType, Sensitivity

EMAIL_RE = re.compile(r"^[\w.+-]+@[\w-]+(\.[\w-]+)+$")
PHONE_RE = re.compile(r"^\+?[\d\s\-().]{8,22}$")
PAN_RE = re.compile(r"^[A-Z]{5}\d{4}[A-Z]$")
AADHAAR_RE = re.compile(r"^\d{4}\s?\d{4}\s?\d{4}$")
SSN_RE = re.compile(r"^\d{3}-\d{2}-\d{4}$")
CARD_RE = re.compile(r"^(?:\d[ -]?){13,19}$")
IPV4_RE = re.compile(r"^(?:\d{1,3}\.){3}\d{1,3}$")
PERSON_NAME_RE = re.compile(r"^[A-Z][a-z]+(?:[ '-][A-Z][a-z'.-]+){1,2}$")

# Column-name hints. Matched against lower-cased word tokens of the name.
_PERSON_WORDS = {
    "customer", "employee", "full", "first", "last", "contact", "person", "user", "client",
    "patient", "student", "owner", "rep", "agent", "member", "applicant", "candidate", "buyer",
}  # fmt: skip
_PERSONAL_HINTS = {
    "email": "Contains email addresses",
    "mail": "Contains email addresses",
    "phone": "Contains phone numbers",
    "mobile": "Contains phone numbers",
    "cell": "Contains phone numbers",
    "address": "Contains addresses",
    "street": "Contains addresses",
    "dob": "Contains dates of birth",
    "birth": "Contains dates of birth",
    "birthday": "Contains dates of birth",
    "ip": "Contains IP addresses",
}
_SENSITIVE_HINTS = {
    "salary": "Pay of individual people",
    "salaries": "Pay of individual people",
    "wage": "Pay of individual people",
    "wages": "Pay of individual people",
    "payroll": "Pay of individual people",
    "compensation": "Pay of individual people",
    "ctc": "Pay of individual people",
    "income": "Income of individual people",
    "pan": "Government ID numbers",
    "aadhaar": "Government ID numbers",
    "aadhar": "Government ID numbers",
    "ssn": "Government ID numbers",
    "passport": "Government ID numbers",
    "health": "Health information",
    "medical": "Health information",
    "sick": "Health information",
    "diagnosis": "Health information",
    "disability": "Health information",
    "religion": "Religious beliefs",
    "caste": "Caste information",
    "ethnicity": "Ethnic origin",
    "race": "Ethnic origin",
    "sexual": "Sexual orientation",
    "password": "Passwords",
    "cvv": "Payment card details",
    "iban": "Bank account details",
}


@dataclass(frozen=True)
class Detection:
    sensitivity: Sensitivity
    reason: str
    kind: SemanticType | None = None  # a personal semantic type, if values prove it


PUBLIC = Detection(Sensitivity.public, "")


def _tokens(name: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9]+", name.lower()) if t]


def luhn_ok(value: str) -> bool:
    digits = [int(c) for c in value if c.isdigit()]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def looks_like_phone(value: str) -> bool:
    if not PHONE_RE.match(value):
        return False
    digits = sum(c.isdigit() for c in value)
    # A decimal like 1234567.89 is a number, not a phone.
    return 10 <= digits <= 13 and not re.search(r"\.\d{1,2}$", value)


def _rate(values: pd.Series, check) -> float:
    if values.empty:
        return 0.0
    return float(values.map(check).mean())


def detect_from_name(name: str) -> Detection:
    tokens = _tokens(name)
    token_set = set(tokens)
    for token in tokens:
        if token in _SENSITIVE_HINTS:
            return Detection(Sensitivity.highly_sensitive, _SENSITIVE_HINTS[token])
    if "card" in token_set and token_set & {"number", "no", "num"}:
        return Detection(Sensitivity.highly_sensitive, "Payment card details")
    if "account" in token_set and "bank" in token_set:
        return Detection(Sensitivity.highly_sensitive, "Bank account details")
    if "name" in token_set and (token_set & _PERSON_WORDS or tokens == ["name"]):
        return Detection(Sensitivity.personal, "Contains people's names")
    for token in tokens:
        if token in _PERSONAL_HINTS:
            return Detection(Sensitivity.personal, _PERSONAL_HINTS[token])
    return PUBLIC


def detect_from_values(values: pd.Series, *, unique_count: int, row_count: int) -> Detection:
    """``values``: a sample of non-null values as strings."""
    if values.empty:
        return PUBLIC
    values = values.str.strip()
    if _rate(values, lambda v: bool(EMAIL_RE.match(v))) >= 0.8:
        return Detection(Sensitivity.personal, "Contains email addresses", SemanticType.email)
    if _rate(values, lambda v: bool(PAN_RE.match(v) or SSN_RE.match(v))) >= 0.8:
        return Detection(Sensitivity.highly_sensitive, "Government ID numbers", SemanticType.government_id)
    if _rate(values, lambda v: bool(CARD_RE.match(v)) and luhn_ok(v)) >= 0.8:
        return Detection(Sensitivity.highly_sensitive, "Payment card details", SemanticType.government_id)
    if _rate(values, lambda v: bool(AADHAAR_RE.match(v))) >= 0.8:
        return Detection(Sensitivity.highly_sensitive, "Government ID numbers", SemanticType.government_id)
    if _rate(values, looks_like_phone) >= 0.8:
        return Detection(Sensitivity.personal, "Contains phone numbers", SemanticType.phone)
    if _rate(values, lambda v: bool(IPV4_RE.match(v))) >= 0.8:
        return Detection(Sensitivity.personal, "Contains IP addresses")
    # Names: capitalised two/three-word values that rarely repeat. Product or
    # company names also look like this but repeat far more often.
    unique_ratio = unique_count / max(row_count, 1)
    if (
        _rate(values, lambda v: bool(PERSON_NAME_RE.match(v))) >= 0.9
        and unique_count >= 50
        and unique_ratio >= 0.15
    ):
        return Detection(Sensitivity.personal, "Looks like people's names", SemanticType.person_name)
    return PUBLIC


def combine(*detections: Detection) -> Detection:
    """The most sensitive detection wins; a proven personal type is kept."""
    best = max(detections, key=lambda d: d.sensitivity.rank)
    kind = next((d.kind for d in detections if d.kind is not None), None)
    return Detection(best.sensitivity, best.reason, kind)


_EMBEDDED = [
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[email]"),
    (re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), "[id]"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[id]"),
    (re.compile(r"(?:\d[ -]?){13,19}"), "[number]"),
    (re.compile(r"\+?\d[\d\s\-().]{8,}\d"), "[phone]"),
]


def redact_text(value: str) -> str:
    """Replace personal details embedded anywhere in a piece of text."""
    for pattern, token in _EMBEDDED:
        value = pattern.sub(token, value)
    return value
