"""Realistic, messy test datasets with known answers, for checking the app end to end with real Claude.

    backend/venv/Scripts/python.exe testdata/generate.py      (Windows)
    backend/venv/bin/python testdata/generate.py              (macOS / Linux)

Writes wholesale_orders.csv, employee_records.xlsx and truth.json (the answers computed from the clean
data before any mess was added). All people, emails and phone numbers are fake.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).parent
rng = np.random.default_rng(20261206)

FIRST = ["Aarav", "Diya", "Kabir", "Meera", "Rohan", "Ananya", "Vikram", "Isha", "Arjun", "Sneha", "Rahul",
         "Pooja", "Nikhil", "Kavya", "Sanjay", "Ritu", "Amit", "Neha", "Karan", "Divya"]
LAST = ["Sharma", "Iyer", "Reddy", "Patel", "Nair", "Gupta", "Mehta", "Singh", "Rao", "Kapoor", "Joshi",
        "Menon", "Das", "Bose", "Kulkarni"]


def person() -> str:
    return f"{rng.choice(FIRST)} {rng.choice(LAST)}"


def email(name: str, domain: str) -> str:
    return name.lower().replace(" ", ".") + f"{rng.integers(1, 99)}@{domain}"


def phone() -> str:
    return f"+91 9{rng.integers(100000000, 999999999)}"


# ---------------------------------------------------------------- wholesale orders
def orders() -> tuple[pd.DataFrame, dict]:
    cities = {"North": ["Delhi", "Chandigarh", "Lucknow"], "South": ["Bengaluru", "Chennai", "Hyderabad"],
              "West": ["Mumbai", "Pune", "Ahmedabad"], "East": ["Kolkata", "Bhubaneswar"]}
    cats = {"Electronics": 4200, "Home & Kitchen": 1400, "Apparel": 900, "Beauty": 650, "Grocery": 320}
    customers = [person() for _ in range(260)]
    reps = ["Asha", "Farhan", "Gita", "Manoj", "Tara", "Vivek"]
    dates = pd.date_range("2024-01-01", "2025-12-31", freq="D")
    rows = []
    for i in range(4200):
        d = dates[rng.integers(len(dates))]
        # Planted: December peak (more orders), North weaker in the second half of 2025.
        if d.month == 12 and rng.random() < 0.45:
            d = d  # keep
        region = rng.choice(list(cities), p=[0.28, 0.30, 0.27, 0.15])
        if region == "North" and d >= pd.Timestamp("2025-07-01") and rng.random() < 0.45:
            region = rng.choice(["South", "West"])
        city = rng.choice(cities[region])
        # Planted: Electronics share grows over time.
        grow = (d - dates[0]).days / len(dates)
        p = np.array([0.22 + 0.18 * grow, 0.24, 0.22, 0.17, 0.15 - 0.02 * grow])
        cat = rng.choice(list(cats), p=p / p.sum())
        units = int(rng.integers(1, 25))
        price = round(cats[cat] * rng.uniform(0.8, 1.25), 0)
        discount = float(rng.choice([0, 5, 10, 15, 20], p=[0.4, 0.25, 0.2, 0.1, 0.05]))
        pay = rng.choice(["UPI", "Card", "Net Banking", "Cash on Delivery"], p=[0.42, 0.26, 0.14, 0.18])
        # Planted: returns much more common with Cash on Delivery.
        r = rng.random()
        status = "Returned" if r < (0.16 if pay == "Cash on Delivery" else 0.04) else (
            "Cancelled" if r > 0.97 else "Delivered")
        name = customers[rng.integers(len(customers))]
        rows.append({"Order ID": f"WO-{100000 + i}", "Order Date": d, "Customer Name": name,
                     "Customer Email": email(name, "example.com"), "Phone": phone(), "City": city,
                     "Region": region, "Category": cat, "Units": units, "Unit Price": price,
                     "Discount %": discount, "Payment Method": pay, "Status": status,
                     "Sales Rep": rng.choice(reps)})
    # December peak: add extra December orders.
    dec = [r.copy() for r in rows if r["Order Date"].month == 12]
    for j, r in enumerate(dec[: len(dec) // 2]):
        r["Order ID"] = f"WO-{200000 + j}"
        rows.append(r)
    clean = pd.DataFrame(rows).sort_values("Order Date").reset_index(drop=True)
    clean["Revenue"] = (clean["Units"] * clean["Unit Price"] * (1 - clean["Discount %"] / 100)).round(2)

    delivered = clean[clean["Status"] != "Cancelled"]
    by_year = clean.groupby(clean["Order Date"].dt.year)["Revenue"].sum()
    north = clean[clean["Region"] == "North"]
    h2 = lambda df, y: df[(df["Order Date"] >= f"{y}-07-01") & (df["Order Date"] <= f"{y}-12-31")]["Revenue"].sum()  # noqa: E731
    pay_ret = clean.groupby("Payment Method")["Status"].apply(lambda s: round((s == "Returned").mean() * 100, 1))
    truth = {
        "rows_clean": len(clean),
        "total_revenue": round(clean["Revenue"].sum(), 2),
        "revenue_by_year": {int(k): round(v, 2) for k, v in by_year.items()},
        "revenue_by_region": clean.groupby("Region")["Revenue"].sum().round(2).to_dict(),
        "revenue_by_category": clean.groupby("Category")["Revenue"].sum().round(2).to_dict(),
        "north_h2_change_pct": round((h2(north, 2025) / h2(north, 2024) - 1) * 100, 1),
        "return_rate_by_payment_pct": pay_ret.to_dict(),
        "orders_by_month_peak": int(clean.groupby(clean["Order Date"].dt.month).size().idxmax()),
        "electronics_share_2024_pct": round(clean[clean["Order Date"].dt.year == 2024].pipe(
            lambda d: d[d["Category"] == "Electronics"]["Revenue"].sum() / d["Revenue"].sum() * 100), 1),
        "electronics_share_2025_pct": round(clean[clean["Order Date"].dt.year == 2025].pipe(
            lambda d: d[d["Category"] == "Electronics"]["Revenue"].sum() / d["Revenue"].sum() * 100), 1),
        "distinct_customers": int(clean["Customer Name"].nunique()),
        "non_cancelled_revenue": round(delivered["Revenue"].sum(), 2),
    }

    # ---- mess, the way real exports look
    messy = clean.copy().astype({"Order Date": object, "Unit Price": object, "City": object, "Discount %": object})
    fmt = rng.choice(["iso", "dmy", "text"], size=len(messy), p=[0.6, 0.3, 0.1])
    messy["Order Date"] = [d.strftime("%Y-%m-%d") if f == "iso" else d.strftime("%d/%m/%Y") if f == "dmy"
                           else d.strftime("%b %d, %Y") for d, f in zip(clean["Order Date"], fmt)]
    money = rng.random(len(messy)) < 0.25
    messy.loc[money, "Unit Price"] = [f"₹{v:,.0f}" for v in clean.loc[money, "Unit Price"]]
    variants = {"Bengaluru": ["Bangalore", "bengaluru", "Bengaluru "], "Mumbai": ["Bombay", "mumbai"],
                "Delhi": ["New Delhi", "delhi"], "Kolkata": ["Calcutta"], "Chennai": ["Madras"]}
    for city, alts in variants.items():
        idx = messy.index[(messy["City"] == city) & (rng.random(len(messy)) < 0.2)]
        messy.loc[idx, "City"] = rng.choice(alts, size=len(idx))
    blanks = rng.random(len(messy)) < 0.06
    messy.loc[blanks, "Discount %"] = ""
    messy.loc[rng.random(len(messy)) < 0.03, "Phone"] = ""
    messy.loc[rng.random(len(messy)) < 0.02, "Sales Rep"] = None
    typo = rng.choice(messy.index, size=4, replace=False)
    messy.loc[typo, "Units"] = 9999  # fat-finger quantities
    messy = messy.drop(columns=["Revenue"])
    messy["Revenue"] = None  # filled below from the messy columns, as the exporting system would
    price_num = pd.to_numeric(messy["Unit Price"].astype(str).str.replace(r"[₹,]", "", regex=True))
    disc = pd.to_numeric(messy["Discount %"], errors="coerce").fillna(0)
    messy["Revenue"] = (messy["Units"] * price_num * (1 - disc / 100)).round(2)
    dupes = messy.sample(35, random_state=7)
    messy = pd.concat([messy, dupes]).sample(frac=1, random_state=3).reset_index(drop=True)
    truth["rows_messy"] = len(messy)
    truth["planted"] = ["35 exact duplicate rows", "4 rows with Units = 9999", "mixed date formats",
                        "₹ prices with thousands separators", "city spelling variants (Bangalore, Bombay, ...)",
                        "6% blank Discount %", "December peak", "North down in H2 2025",
                        "Electronics share growing", "returns ~4x higher with Cash on Delivery"]
    return messy, truth


# ---------------------------------------------------------------- employee records
def employees() -> tuple[pd.DataFrame, dict]:
    depts = {"Engineering": 260, "Sales": 190, "Operations": 160, "Customer Support": 140, "Finance": 52,
             "Legal": 8}  # Legal is too small to report salaries for (under 10 people)
    base = {"Engineering": 1_650_000, "Sales": 950_000, "Operations": 780_000, "Customer Support": 520_000,
            "Finance": 1_200_000, "Legal": 2_100_000}
    rows = []
    n = 0
    for dept, count in depts.items():
        for _ in range(count):
            n += 1
            level = rng.choice(["L1", "L2", "L3", "L4"], p=[0.35, 0.33, 0.22, 0.10])
            salary = base[dept] * {"L1": 0.7, "L2": 1.0, "L3": 1.45, "L4": 2.1}[level] * rng.uniform(0.85, 1.15)
            overtime = rng.random() < (0.45 if dept in ("Customer Support", "Sales") else 0.22)
            sat = int(np.clip(round(rng.normal(3.6 - (0.9 if overtime else 0), 0.9)), 1, 5))
            tenure = round(float(rng.gamma(2.2, 1.8)), 1)
            promo = int(min(tenure, rng.integers(0, 7)))
            # Planted: leaving is linked to overtime, low satisfaction and years since promotion.
            logit = -2.6 + 1.5 * overtime + 0.75 * (3 - sat) + 0.25 * promo - 0.15 * tenure
            left = rng.random() < 1 / (1 + np.exp(-logit))
            name = person()
            rows.append({"Employee ID": f"E{10000 + n}", "Full Name": name,
                         "Work Email": email(name, "corp.example"), "Department": dept, "Job Level": level,
                         "Annual Salary (INR)": round(salary, -3), "Age": int(rng.integers(22, 60)),
                         "Gender": rng.choice(["Female", "Male", "Non-binary"], p=[0.44, 0.53, 0.03]),
                         "Tenure (years)": tenure, "Overtime": "Yes" if overtime else "No",
                         "Satisfaction (1-5)": sat, "Years Since Promotion": promo,
                         "Manager": person(), "Left Company": "Yes" if left else "No"})
    df = pd.DataFrame(rows).sample(frac=1, random_state=11).reset_index(drop=True)
    att = lambda s: round((s == "Yes").mean() * 100, 1)  # noqa: E731
    truth = {
        "rows": len(df),
        "attrition_pct": att(df["Left Company"]),
        "attrition_by_overtime_pct": df.groupby("Overtime")["Left Company"].apply(att).to_dict(),
        "attrition_by_department_pct": df.groupby("Department")["Left Company"].apply(att).to_dict(),
        "avg_satisfaction": round(df["Satisfaction (1-5)"].mean(), 2),
        "median_salary_by_department": df.groupby("Department")["Annual Salary (INR)"].median().to_dict(),
        "legal_headcount": int((df["Department"] == "Legal").sum()),
        "planted": ["attrition linked to overtime, low satisfaction, years since promotion",
                    "Legal has 8 people: its salary figures must never be shown"],
    }
    df.loc[rng.random(len(df)) < 0.04, "Satisfaction (1-5)"] = None
    return df, truth


if __name__ == "__main__":
    o, o_truth = orders()
    o.to_csv(HERE / "wholesale_orders.csv", index=False, encoding="utf-8")
    e, e_truth = employees()
    e.to_excel(HERE / "employee_records.xlsx", index=False, sheet_name="Employees")
    (HERE / "truth.json").write_text(json.dumps({"wholesale_orders": o_truth, "employee_records": e_truth},
                                                indent=2, default=str), encoding="utf-8")
    print(f"wholesale_orders.csv: {len(o)} rows; employee_records.xlsx: {len(e)} rows; truth.json written")
