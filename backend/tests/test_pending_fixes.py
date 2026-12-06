"""What unanswered cleaning questions would change (insights/pending.py)."""

from __future__ import annotations

import pandas as pd

from app.insights.metrics import Metric
from app.insights.pending import measure
from app.pipeline.cleaning import CleaningPlan, Fix, FixKind

REVENUE = Metric(key="revenue", label="Revenue", kind="sum", format="money", column="revenue", unit="₹")
RETURN_RATE = Metric(
    key="returned", label="Returned", kind="rate", format="rate", column="returned", positive="Yes"
)


def _df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "city": ["Mumbai"] * 10 + ["Bombay"] * 5,
            "units": [2] * 14 + [9999],
            "revenue": [100.0] * 14 + [600.0],
            "returned": ["No"] * 13 + ["Yes", "Yes"],
        }
    )


def _fix(kind: FixKind, column: str, *, applied: bool = False, safety: str = "proposed", **params) -> Fix:
    return Fix(
        id=f"{kind.value}:{column}",
        kind=kind,
        column=column,
        safety=safety,
        applied=applied,
        done_text="done",
        question=f"Fix {column}?",
        detail="",
        affected=1,
        params=params,
    )


OUTLIER = _fix(FixKind.drop_outliers, "units", threshold=1000)
MERGE = _fix(FixKind.merge_values, "city", mapping={"Bombay": "Mumbai"})


def test_an_open_outlier_fix_moves_the_main_number():
    result = measure(_df(), CleaningPlan(fixes=[MERGE, OUTLIER], rows_before=15), REVENUE)
    assert result is not None
    assert (result.now, result.with_fixes, result.change) == ("₹2,000", "₹1,400", "-30.0%")
    assert result.rows_now == 15 and result.rows_with_fixes == 14
    assert result.noticeable
    by_id = {f.fix_id: f for f in result.fixes}
    assert by_id[OUTLIER.id].change == "-30.0%" and by_id[OUTLIER.id].rows_change == -1
    # A merge only regroups: the total doesn't move.
    assert by_id[MERGE.id].change is None and by_id[MERGE.id].change_pct == 0.0


def test_only_regrouping_fixes_are_not_noticeable():
    result = measure(_df(), CleaningPlan(fixes=[MERGE], rows_before=15), REVENUE)
    assert result is not None and not result.noticeable and result.change is None


def test_applied_and_automatic_fixes_are_not_open_questions():
    applied = _fix(FixKind.drop_outliers, "units", applied=True, threshold=1000)
    auto = _fix(FixKind.remove_duplicates, "units", safety="auto")
    assert measure(_df(), CleaningPlan(fixes=[applied, auto], rows_before=15), REVENUE) is None
    assert measure(_df(), None, REVENUE) is None


def test_rates_change_in_points():
    result = measure(_df(), CleaningPlan(fixes=[OUTLIER], rows_before=15), RETURN_RATE)
    assert result is not None
    assert (result.now, result.with_fixes, result.change) == ("13.3%", "7.1%", "-6.2 pts")
    assert result.noticeable


def test_a_fix_that_cannot_be_applied_is_listed_without_a_number():
    broken = _fix(FixKind.drop_outliers, "no_such_column", threshold=1)
    result = measure(_df(), CleaningPlan(fixes=[broken, OUTLIER], rows_before=15), REVENUE)
    assert result is not None
    by_id = {f.fix_id: f for f in result.fixes}
    assert by_id[broken.id].change is None
    assert result.with_fixes == "₹1,400"  # the others are still measured
