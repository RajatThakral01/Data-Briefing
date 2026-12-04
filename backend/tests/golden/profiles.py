"""Expected Column Intelligence results for the sample datasets.

Each column lists the acceptable semantic types and roles (some columns have
more than one reasonable answer) and, for private columns, the minimum
sensitivity. Used by unit tests (rules) and scripts/eval_profiles.py (Claude).
"""

from __future__ import annotations

P, HS = "personal", "highly_sensitive"

# column: (accepted types, accepted roles, minimum sensitivity or None)
GOLDEN: dict[str, dict] = {
    "retail_sales": {
        "main": {"Revenue"},
        "columns": {
            "Order ID": ({"identifier"}, {"identifier"}, None),
            "Order Date": ({"date"}, {"time"}, None),
            "Customer Name": ({"person_name"}, {"identifier", "ignore"}, P),
            "Customer Email": ({"email"}, {"identifier", "ignore"}, P),
            "City": ({"location"}, {"dimension"}, None),
            "Category": ({"category"}, {"dimension"}, None),
            "Product": ({"category"}, {"dimension"}, None),
            "Channel": ({"category"}, {"dimension"}, None),
            "Quantity": ({"quantity", "count"}, {"metric"}, None),
            "Unit Price": ({"money"}, {"metric"}, None),
            "Discount %": ({"percent"}, {"metric", "dimension"}, None),
            "Revenue": ({"money"}, {"metric"}, None),
            "Payment Method": ({"category"}, {"dimension"}, None),
            "Rating": ({"score"}, {"metric"}, None),
            "Returned": ({"boolean"}, {"metric", "dimension"}, None),
        },
    },
    "saas_churn": {
        "main": {"Churned"},
        "columns": {
            "Customer ID": ({"identifier"}, {"identifier"}, None),
            "Company": ({"category", "identifier", "text"}, {"dimension", "identifier", "ignore"}, None),
            "Contact Email": ({"email"}, {"identifier", "ignore"}, P),
            "Signup Date": ({"date"}, {"time"}, None),
            "Plan": ({"category"}, {"dimension"}, None),
            "Contract": ({"category", "boolean"}, {"dimension"}, None),
            "Region": ({"location", "category"}, {"dimension"}, None),
            "Industry": ({"category"}, {"dimension"}, None),
            "Seats": ({"count", "quantity", "number"}, {"metric"}, None),
            "MRR (USD)": ({"money"}, {"metric"}, None),
            "Tenure (months)": ({"number", "count", "quantity"}, {"metric"}, None),
            "Support Tickets (90d)": ({"count", "number"}, {"metric"}, None),
            "Days Since Last Login": ({"number", "count", "quantity"}, {"metric"}, None),
            "Feature Adoption %": ({"percent"}, {"metric"}, None),
            "NPS": ({"score"}, {"metric"}, None),
            "Churned": ({"boolean"}, {"metric"}, None),
        },
    },
    "marketing_campaigns": {
        "main": {"Revenue", "Conversions"},
        "columns": {
            "Week Starting": ({"date"}, {"time"}, None),
            "Campaign": ({"category", "text", "identifier"}, {"dimension", "identifier", "ignore"}, None),
            "Channel": ({"category"}, {"dimension"}, None),
            "Audience": ({"category", "boolean"}, {"dimension"}, None),
            "Region": ({"location", "category"}, {"dimension"}, None),
            "Spend": ({"money"}, {"metric"}, None),
            "Impressions": ({"count"}, {"metric"}, None),
            "Clicks": ({"count"}, {"metric"}, None),
            "Leads": ({"count"}, {"metric"}, None),
            "Conversions": ({"count"}, {"metric"}, None),
            "Revenue": ({"money"}, {"metric"}, None),
        },
    },
    "hr_attrition": {
        "main": {"Attrition"},
        "columns": {
            "Employee ID": ({"identifier"}, {"identifier"}, None),
            "Full Name": ({"person_name"}, {"identifier", "ignore"}, P),
            "Work Email": ({"email"}, {"identifier", "ignore"}, P),
            "Mobile Number": ({"phone"}, {"identifier", "ignore"}, P),
            "PAN Number": ({"government_id"}, {"identifier", "ignore"}, HS),
            "Department": ({"category"}, {"dimension"}, None),
            "Job Role": ({"category"}, {"dimension"}, None),
            "Location": ({"location", "category"}, {"dimension"}, None),
            "Hire Date": ({"date"}, {"time"}, None),
            "Monthly Salary (INR)": ({"money"}, {"metric"}, HS),
            "Overtime": ({"boolean", "category"}, {"dimension", "metric"}, None),
            "Avg Weekly Hours": ({"number", "quantity"}, {"metric"}, None),
            "Satisfaction (1-5)": ({"score"}, {"metric"}, None),
            "Years Since Last Promotion": ({"number", "count", "quantity"}, {"metric"}, None),
            "Manager Rating (1-5)": ({"score"}, {"metric"}, None),
            "Training Hours (last year)": ({"number", "quantity", "count"}, {"metric"}, None),
            "Commute Distance (km)": ({"number", "quantity"}, {"metric"}, None),
            "Sick Leave Days": ({"count", "number", "quantity"}, {"metric"}, HS),
            "Attrition": ({"boolean"}, {"metric"}, None),
        },
    },
}

_RANK = ["public", "internal", "personal", "highly_sensitive"]


def score(sample: str, profile) -> dict:
    """Compare a DatasetProfile against the golden expectations."""
    expected = GOLDEN[sample]
    wrong, privacy_misses = [], []
    for column in profile.columns:
        types, roles, min_sensitivity = expected["columns"][column.name]
        if column.semantic_type.value not in types or column.role.value not in roles:
            wrong.append(f"{column.name}: {column.semantic_type.value}/{column.role.value}")
        if min_sensitivity and _RANK.index(column.sensitivity.value) < _RANK.index(min_sensitivity):
            privacy_misses.append(f"{column.name}: {column.sensitivity.value}")
    total = len(expected["columns"])
    return {
        "accuracy": (total - len(wrong)) / total,
        "wrong": wrong,
        "privacy_misses": privacy_misses,
        "main_ok": profile.main_metric in expected["main"],
    }
