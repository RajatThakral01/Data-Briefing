from __future__ import annotations

import pandas as pd

from app.pipeline import parsing


def _s(*values):
    return pd.Series(list(values), dtype="string")


def test_to_number_handles_symbols_and_formats():
    parsed = parsing.to_number(_s("₹1,299", "45%", "Rs. 300", "(250)", "$1,234.50", "abc", None))
    assert parsed.tolist()[:5] == [1299.0, 45.0, 300.0, -250.0, 1234.5]
    assert parsed.isna().tolist()[5:] == [True, True]


def test_phone_numbers_are_not_numbers():
    assert parsing.to_number(_s("+91 98765 43210")).isna().all()


def test_mixed_date_formats():
    parsed = parsing.to_datetime(_s("2024-03-15", "15/03/2024", "Mar 15, 2024", "not a date"))
    assert parsed.iloc[:3].dt.strftime("%Y-%m-%d").tolist() == ["2024-03-15"] * 3
    assert pd.isna(parsed.iloc[3])


def test_month_first_detected_when_day_is_second():
    parsed = parsing.to_datetime(_s("03/25/2024", "04/01/2024"))
    assert parsed.dt.strftime("%Y-%m-%d").tolist() == ["2024-03-25", "2024-04-01"]


def test_plain_numbers_are_not_dates():
    assert parsing.to_datetime(pd.Series([20240101, 5])).isna().all()


def test_bool_values():
    assert parsing.bool_values(_s("No", "Yes", "No")) == ("Yes", "No")
    assert parsing.bool_values(pd.Series([0, 1, 1])) == ("1", "0")
    assert parsing.bool_values(_s("Monthly", "Annual")) is None


def test_currency_symbol():
    assert parsing.currency_symbol(_s("₹1,200", "300", "₹50")) == "₹"
    assert parsing.currency_symbol(_s("USD 30", "USD 10")) == "$"
    assert parsing.currency_symbol(_s("30", "10")) is None
