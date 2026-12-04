from __future__ import annotations

import pandas as pd
import pytest

from app.core.files import load_table
from app.core.samples import SAMPLES, read_sample_bytes
from app.pipeline import cleaning
from app.pipeline.cleaning import AIMergeGroup, AIMergeSuggestions, FixKind
from app.pipeline.column_intelligence import rule_profile
from app.pipeline.profiler import profile_frame
from tests.conftest import fake_response


def _sample(sample_id: str) -> pd.DataFrame:
    return load_table(read_sample_bytes(SAMPLES[sample_id]))


def _profile(df: pd.DataFrame, row_meaning: str = "Each row is one order."):
    profile = rule_profile(profile_frame(df), "data.csv")
    return profile.model_copy(update={"row_meaning": row_meaning})


def _plan_without_ai(fake_claude, df, profile=None):
    fake_claude.queue(fake_response(stop_reason="refusal"))
    return cleaning.build_plan(df, profile or _profile(df))


def _kinds(plan, kind):
    return [f for f in plan.fixes if f.kind == kind]


# ── Samples: the planted mess is found ───────────────────────────────────────

EXPECTED_DUPLICATES = {"retail_sales": 37, "saas_churn": 12, "marketing_campaigns": 9, "hr_attrition": 6}


@pytest.mark.parametrize("sample_id", list(SAMPLES))
def test_samples_duplicates_and_undo_is_exact(fake_claude, sample_id):
    raw = _sample(sample_id)
    plan = _plan_without_ai(fake_claude, raw)
    assert plan.fix("remove_duplicates").affected == EXPECTED_DUPLICATES[sample_id]
    clean = cleaning.replay(raw, plan)
    assert len(clean) == len(raw) - EXPECTED_DUPLICATES[sample_id]

    # Undo: switching a fix off gives exactly the data as if it had never been applied.
    for fix in plan.fixes:
        off = cleaning.set_applied(plan, fix.id, False)
        never = plan.model_copy(update={"fixes": [f for f in off.fixes if f.id != fix.id]})
        pd.testing.assert_frame_equal(cleaning.replay(raw, off), cleaning.replay(raw, never))
    # And switching it back on restores the cleaned data.
    first = plan.fixes[0]
    back = cleaning.set_applied(cleaning.set_applied(plan, first.id, False), first.id, True)
    pd.testing.assert_frame_equal(cleaning.replay(raw, back), clean)
    # The raw upload is never modified.
    pd.testing.assert_frame_equal(raw, _sample(sample_id))


def test_retail_mess(fake_claude):
    raw = _sample("retail_sales")
    plan = _plan_without_ai(fake_claude, raw)
    price = plan.fix("convert_numbers:Unit Price")
    assert price and price.applied and "₹ signs" in price.detail
    dates = plan.fix("standardise_dates:Order Date")
    assert dates and "3 date formats" in dates.detail
    assert plan.fix("tidy_text:City").applied
    merged = {v for f in _kinds(plan, FixKind.merge_values) for v in f.params["mapping"]}
    assert {"Bombay", "Bangalore", "New Delhi"} <= merged
    assert plan.merges_by == "rules"
    assert plan.fix("remove_duplicates").done_text == "Removed 37 repeated orders"

    clean = cleaning.replay(raw, plan)
    assert pd.api.types.is_float_dtype(clean["Unit Price"])
    assert pd.api.types.is_datetime64_any_dtype(clean["Order Date"])
    assert clean["Order Date"].notna().all()
    assert not clean["City"].isin(["delhi ", "DELHI", "mumbai "]).any()


def test_marketing_and_saas_mess(fake_claude):
    marketing = _plan_without_ai(fake_claude, _sample("marketing_campaigns"))
    assert "$ signs" in marketing.fix("convert_numbers:Spend").detail
    assert marketing.fix("tidy_text:Channel").params["mapping"]["google search"] == "Google Search"
    saas = _plan_without_ai(fake_claude, _sample("saas_churn"))
    assert saas.fix("tidy_text:Industry").affected > 0


def test_iso_dates_are_never_read_day_first(fake_claude):
    raw = _sample("saas_churn")
    plan = _plan_without_ai(fake_claude, raw)
    dates = cleaning.replay(
        raw, plan.model_copy(update={"fixes": [plan.fix("standardise_dates:Signup Date")]})
    )
    expected = pd.to_datetime(raw["Signup Date"], format="ISO8601")
    pd.testing.assert_series_equal(dates["Signup Date"], expected.astype("datetime64[ns]"), check_names=False)


def test_private_columns_are_never_rewritten(fake_claude):
    raw = _sample("hr_attrition")
    profile = _profile(raw, "Each row is one employee.")
    plan = _plan_without_ai(fake_claude, raw, profile)
    private = {c.name for c in profile.columns if c.sensitivity.is_private}
    touched = {f.column for f in plan.fixes if f.kind in (FixKind.tidy_text, FixKind.merge_values)}
    assert not private & touched
    # No private value appears in examples shown to the user.
    shown = str([f.examples for f in plan.fixes])
    for column in ["Full Name", "Work Email", "Mobile Number", "PAN Number"]:
        for value in raw[column].dropna().astype(str).unique()[:200]:
            assert value not in shown


# ── Detectors on small frames ────────────────────────────────────────────────


def _frame(**columns) -> pd.DataFrame:
    """A small frame with a unique order ID, so rows are not duplicates of each other."""
    n = len(next(iter(columns.values())))
    data = {"Order ID": [f"ORD-{i:05d}" for i in range(n)]}
    data |= {
        k: pd.array(v, dtype="string") if isinstance(v[0], str | None) else v for k, v in columns.items()
    }
    return pd.DataFrame(data)


def test_repeats_in_a_narrow_table_are_asked_not_removed(fake_claude):
    """With one or two columns, identical rows are usually real (two sales in the same city)."""
    df = pd.DataFrame({"City": pd.array(["Pune", "Delhi", "Pune", "Mumbai"] * 30, dtype="string")})
    fix = _plan_without_ai(fake_claude, df).fix("remove_duplicates")
    assert fix.safety == "proposed" and not fix.applied
    assert fix.question.startswith("Remove")


def test_proposals_are_not_applied_by_default(fake_claude):
    amounts = [100.0] * 300 + [None] * 5 + [99_999.0]
    df = _frame(
        Region=["North", "South", "north ", "Sth"] * 76 + ["North"] * 2,
        Amount=amounts,
        Notes=[None] * 300 + ["x"] * 6,
    )
    plan = _plan_without_ai(fake_claude, df)
    proposed = [f for f in plan.fixes if f.safety == "proposed"]
    assert {f.kind for f in proposed} >= {FixKind.fill_missing, FixKind.drop_outliers}
    assert all(not f.applied for f in proposed)
    assert all(f.applied for f in plan.fixes if f.safety == "auto")

    outlier = plan.fix("drop_outliers:Amount")
    assert outlier.affected == 1
    assert outlier.question.startswith("1 order has an unusually high amount")
    accepted = cleaning.set_applied(plan, outlier.id, True)
    assert cleaning.replay(df, accepted)["Amount"].max() == 100.0


def test_long_tail_is_not_called_an_outlier(fake_claude):
    # A gradual tail: big values, but none far apart from the rest.
    df = _frame(Amount=[100.0] * 990 + [1000.0 + 200 * i for i in range(10)])
    plan = _plan_without_ai(fake_claude, df)
    assert plan.fix("drop_outliers:Amount") is None


def test_mostly_empty_column_is_proposed_hidden(fake_claude):
    df = _frame(Region=["North", "South"] * 50, Comments=["ok"] * 10 + [None] * 90)
    plan = _plan_without_ai(fake_claude, df)
    hide = [f for f in plan.fixes if f.kind == FixKind.hide_column]
    assert [f.column for f in hide] == ["Comments"]
    accepted = cleaning.set_applied(plan, hide[0].id, True)
    assert accepted.hidden_columns == ["Comments"]
    assert "Comments" in cleaning.replay(df, accepted).columns  # kept in the data, skipped in analysis


def test_unreadable_numbers_are_counted(fake_claude):
    df = _frame(Price=["₹1,200", "₹300", "450", "₹99"] * 10 + ["n/a", "unknown"])
    plan = _plan_without_ai(fake_claude, df)
    fix = plan.fix("convert_numbers:Price")
    assert "2 values couldn't be read" in fix.detail
    assert fix.examples[0] == {"before": "₹1,200", "after": "1200"}


def test_merge_suggestions_stop_calling_claude_after_the_allowance(fake_claude):
    """Column edits rebuild the plan; after a few AI calls per file the rules take over."""
    df = _frame(City=["Mumbai"] * 50 + ["Bombay"] * 5 + ["Pune"] * 30)
    for _ in range(cleaning.MAX_AI_MERGE_CALLS_PER_FILE):
        fake_claude.queue(fake_response(parsed=AIMergeSuggestions(groups=[])))
        assert cleaning.build_plan(df, _profile(df), session_id="s-merges").merges_by == "ai"
    calls = len(fake_claude.calls)
    assert cleaning.build_plan(df, _profile(df), session_id="s-merges").merges_by == "rules"
    assert len(fake_claude.calls) == calls


def test_claude_merge_suggestions_are_validated(fake_claude):
    df = _frame(City=["Mumbai"] * 50 + ["Bombay"] * 5 + ["Pune"] * 30 + ["Poona"] * 3)
    fake_claude.queue(
        fake_response(
            parsed=AIMergeSuggestions(
                groups=[
                    AIMergeGroup(column="City", canonical="Mumbai", variants=["Bombay", "Mumbai"]),
                    AIMergeGroup(column="City", canonical="Pune", variants=["Poona", "Bombay"]),  # reused
                    AIMergeGroup(column="City", canonical="Delhi", variants=["New Delhi"]),  # invented
                    AIMergeGroup(column="Nope", canonical="a", variants=["b"]),
                ]
            )
        )
    )
    plan = cleaning.build_plan(df, _profile(df))
    merges = _kinds(plan, FixKind.merge_values)
    assert plan.merges_by == "ai"
    assert [f.params["mapping"] for f in merges] == [{"Bombay": "Mumbai"}, {"Poona": "Pune"}]
    assert merges[0].question == "‘Bombay’ and ‘Mumbai’ look like the same city. Merge them?"
    assert merges[0].detail == "Affects 5 orders in ‘City’."
    # Only value counts of a public grouping column were sent.
    prompt = fake_claude.calls[0]["messages"][0]["content"]
    assert '"Bombay": 5' in prompt


def test_change_log(fake_claude):
    raw = _sample("retail_sales")
    text = cleaning.change_log(_plan_without_ai(fake_claude, raw), "retail_sales.csv")
    assert text.startswith("Changes made to retail_sales.csv")
    assert "- Removed 37 repeated orders." in text
    assert "Suggested but not applied:" in text


@pytest.mark.parametrize(
    ("meaning", "nouns"),
    [
        ("Each row is one order.", ("order", "orders")),
        ("Each row is one weekly campaign entry.", ("campaign entry", "campaign entries")),
        ("Each row is one employee.", ("employee", "employees")),
        ("Rows are things.", ("row", "rows")),
        ("Each row is one order line for a product sold to a customer.", ("order line", "order lines")),
        ("Each row is one campaign's results for one week.", ("row", "rows")),
        ("Each row is one order placed online.", ("order", "orders")),
        ("Each row is one customer account", ("account", "accounts")),
    ],
)
def test_row_nouns(meaning, nouns):
    profile = _profile(_frame(A=["x", "y"]), meaning)
    assert cleaning.row_nouns(profile) == nouns


def test_unknown_fix(fake_claude):
    plan = _plan_without_ai(fake_claude, _frame(A=["x", "y"]))
    with pytest.raises(cleaning.UnknownFix):
        cleaning.set_applied(plan, "nope", True)
