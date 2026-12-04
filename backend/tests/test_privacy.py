from __future__ import annotations

import pandas as pd
import pytest

from app.pipeline.models import SemanticType, Sensitivity
from app.privacy import detectors
from app.privacy.masking import mask_value


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Customer Name", Sensitivity.personal),
        ("Name", Sensitivity.personal),
        ("Work Email", Sensitivity.personal),
        ("Mobile Number", Sensitivity.personal),
        ("Date of Birth", Sensitivity.personal),
        ("Monthly Salary (INR)", Sensitivity.highly_sensitive),
        ("PAN Number", Sensitivity.highly_sensitive),
        ("Sick Leave Days", Sensitivity.highly_sensitive),
        ("Card Number", Sensitivity.highly_sensitive),
        ("Product Name", Sensitivity.public),
        ("Campaign Name", Sensitivity.public),
        ("Company", Sensitivity.public),
        ("Revenue", Sensitivity.public),
        ("Shipping Mode", Sensitivity.public),
    ],
)
def test_name_hints(name, expected):
    assert detectors.detect_from_name(name).sensitivity == expected


def _values(*items: str) -> pd.Series:
    return pd.Series(list(items) * 30)


@pytest.mark.parametrize(
    ("values", "kind"),
    [
        (_values("ana@x.example", "bo.b+1@y.co.in"), SemanticType.email),
        (_values("+91 98765 43210", "98765-43210"), SemanticType.phone),
        (_values("ABCDE1234F", "PQRSX9876Z"), SemanticType.government_id),
        (_values("4111 1111 1111 1111", "5500-0000-0000-0004"), SemanticType.government_id),
    ],
)
def test_value_detection(values, kind):
    detection = detectors.detect_from_values(values, unique_count=200, row_count=len(values))
    assert detection.kind == kind
    assert detection.sensitivity.is_private


def test_person_names_detected_only_when_rarely_repeated():
    first = ["Riya", "Arjun", "Meera", "Kabir", "Tanvi", "Rohan", "Isha", "Dev", "Zoya", "Yash"]
    last = ["Rao", "Shah", "Iyer", "Nair", "Gupta", "Mehta", "Joshi", "Bose", "Khan", "Singh"]
    people = pd.Series([f"{f} {surname}" for f in first for surname in last] * 3)
    found = detectors.detect_from_values(people, unique_count=100, row_count=300)
    assert found.kind == SemanticType.person_name

    products = pd.Series(["Wireless Earbuds", "Power Bank", "Yoga Mat"] * 2000)
    assert detectors.detect_from_values(products, unique_count=3, row_count=6000).kind is None


def test_numbers_and_decimals_are_not_phones():
    values = _values("1234567.89", "45210.5")
    assert detectors.detect_from_values(values, unique_count=2, row_count=60) == detectors.PUBLIC


def test_luhn():
    assert detectors.luhn_ok("4111111111111111")
    assert not detectors.luhn_ok("4111111111111112")


@pytest.mark.parametrize(
    ("value", "kind", "expected"),
    [
        ("riya.rao@example.com", SemanticType.email, "r***@example.com"),
        ("+91 98765 43210", SemanticType.phone, "**********10"),
        ("Riya Rao", SemanticType.person_name, "R. R."),
        ("ABCDE1234F", SemanticType.government_id, "•" * 8 + "4F"),
        (125000, SemanticType.money, "•" * 4),
        (None, SemanticType.email, None),
    ],
)
def test_masking(value, kind, expected):
    assert mask_value(value, kind) == expected
