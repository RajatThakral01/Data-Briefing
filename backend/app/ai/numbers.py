"""Keeping the AI's numbers honest.

Wherever Claude writes text for the user (the briefing, Ask AI answers), every
number must come from a placeholder that code fills in from a computed value.
These helpers find any digit Claude typed itself. Dates, and names given as
text, may be copied.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

STRIP = ".,;:!?()[]\"'‘’“”"
DIGIT_TOKEN_RE = re.compile(r"\S*\d\S*")

_MONTHS = "jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec"
DATE_RE = re.compile(
    rf"\b\d{{1,2}}(?:st|nd|rd|th)? (?:{_MONTHS})[a-z]*,? \d{{4}}\b"  # 11 Aug 2025
    rf"|\b(?:{_MONTHS})[a-z]* \d{{1,2}}(?:st|nd|rd|th)?,? \d{{4}}\b"  # Aug 11, 2025
    rf"|\b(?:{_MONTHS})[a-z]* \d{{1,2}}(?:st|nd|rd|th)?\b"  # August 11th
    rf"|\b\d{{1,2}}(?:st|nd|rd|th)? (?:{_MONTHS})[a-z]*\b"  # 1 January
    rf"|\b(?:{_MONTHS})[a-z]*,? (?=\d{{4}}\b)",  # July 2024 (the year itself is checked separately)
    re.IGNORECASE,
)


def name_tokens(texts: Iterable[str]) -> set[str]:
    """Words from names and labels, so "Support Tickets (90d)" or "Tier 2" may be written."""
    tokens = {token.strip(STRIP).lower() for token in " ".join(texts).split()}
    # "Satisfaction (1-5)" may be written "1 to 5": its parts count too.
    tokens |= {part for token in tokens for part in re.split(r"[-–/:]", token) if part}
    return tokens - {""}


def year_tokens(first: int, last: int) -> set[str]:
    return {str(year) for year in range(first, last + 1)}


def typed_numbers(
    where: str,
    text: str,
    placeholder_re: re.Pattern[str],
    known: set[str] | dict,
    allowed: set[str],
    copyable: Iterable[str] = (),
) -> list[str]:
    """Plain-language problems with ``text``: unknown placeholders and digits typed directly."""
    errors = []
    for placeholder in placeholder_re.findall(text):
        if placeholder not in known:
            errors.append(f"In the {where}, {{{placeholder}}} is not one of the given placeholders.")
    bare = placeholder_re.sub(" ", text)
    if "{" in bare or "}" in bare:
        errors.append(
            f"In the {where}, there is a {{...}} placeholder that was not given; use only the listed ones "
            "and write names and dates as words."
        )
    for phrase in sorted(set(copyable), key=len, reverse=True):
        if phrase:
            bare = re.sub(re.escape(phrase), " ", bare, flags=re.IGNORECASE)
    bare = DATE_RE.sub(" ", bare)
    for token in DIGIT_TOKEN_RE.findall(bare):
        clean = token.strip(STRIP).lower()
        if clean and clean not in allowed:
            errors.append(f"In the {where}, '{token}' is a number typed directly; use a placeholder instead.")
    return errors


def render(text: str, placeholder_re: re.Pattern[str], displays: dict[str, str]) -> str:
    return placeholder_re.sub(lambda m: displays[m.group(1)], text)
