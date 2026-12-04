"""Generate the four demo datasets.

Run from the backend folder:  python -m samples.generate

The data is synthetic and deterministic (fixed seed). Each file has business
patterns planted for the insights engine to find, and realistic mess (text
numbers, mixed date formats, inconsistent labels, blanks, duplicates) for the
cleaning step to fix. Names, emails, phone numbers and ID numbers are fake.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parent
rng = np.random.default_rng(42)

FIRST = [
    "Aarav",
    "Vivaan",
    "Aditya",
    "Vihaan",
    "Arjun",
    "Sai",
    "Reyansh",
    "Ayaan",
    "Krishna",
    "Ishaan",
    "Ananya",
    "Diya",
    "Aadhya",
    "Saanvi",
    "Pari",
    "Myra",
    "Anika",
    "Navya",
    "Kiara",
    "Riya",
    "Rohan",
    "Kabir",
    "Meera",
    "Neha",
    "Pooja",
    "Rahul",
    "Sneha",
    "Vikram",
    "Priya",
    "Karan",
    "Tanvi",
    "Nikhil",
    "Isha",
    "Manav",
    "Zoya",
    "Dev",
    "Simran",
    "Yash",
    "Aditi",
    "Harsh",
]
LAST = [
    "Sharma",
    "Verma",
    "Gupta",
    "Mehta",
    "Iyer",
    "Reddy",
    "Nair",
    "Patel",
    "Shah",
    "Rao",
    "Kapoor",
    "Malhotra",
    "Joshi",
    "Desai",
    "Kulkarni",
    "Banerjee",
    "Chatterjee",
    "Singh",
    "Khan",
    "Pillai",
    "Menon",
    "Agarwal",
    "Bose",
    "Saxena",
    "Chopra",
]
EMAIL_DOMAINS = ["example.com", "example.in", "example.net", "example.org"]


def _names(n: int) -> list[str]:
    return [f"{rng.choice(FIRST)} {rng.choice(LAST)}" for _ in range(n)]


def _email(name: str, i: int, domain: str | None = None) -> str:
    first, last = name.lower().split(" ", 1)
    return f"{first}.{last}{i % 97}@{domain or rng.choice(EMAIL_DOMAINS)}"


def _fmt_date(d: date, style: int) -> str:
    if style == 0:
        return d.isoformat()
    if style == 1:
        return d.strftime("%d/%m/%Y")
    return d.strftime("%b %d, %Y")


def _add_duplicates(df: pd.DataFrame, n: int) -> pd.DataFrame:
    dupes = df.sample(n, random_state=7)
    return pd.concat([df, dupes]).sample(frac=1, random_state=8).reset_index(drop=True)


def _blank(df: pd.DataFrame, column: str, share: float) -> None:
    mask = rng.random(len(df)) < share
    df.loc[mask, column] = None


# ── Retail sales (₹) ─────────────────────────────────────────────────────────


def retail_sales() -> pd.DataFrame:
    cities = {
        "Mumbai": (0.20, 2.1),
        "Delhi": (0.18, 1.3),
        "Bengaluru": (0.16, 1.5),
        "Hyderabad": (0.11, 1.1),
        "Chennai": (0.10, 1.0),
        "Pune": (0.10, 1.0),
        "Kolkata": (0.08, 0.95),
        "Ahmedabad": (0.07, 0.9),
    }
    categories = {
        "Electronics": (
            0.22,
            9000,
            ["Wireless Earbuds", "Smartwatch", "Bluetooth Speaker", "Power Bank", "Tablet"],
        ),
        "Fashion": (
            0.24,
            1600,
            ["Cotton Kurta", "Denim Jeans", "Running Shoes", "Silk Saree", "Leather Wallet"],
        ),
        "Home & Kitchen": (
            0.18,
            2400,
            ["Mixer Grinder", "Non-stick Pan Set", "Bedsheet Set", "Air Fryer", "Water Purifier"],
        ),
        "Beauty": (0.14, 700, ["Face Serum", "Sunscreen SPF 50", "Hair Oil", "Lipstick Set", "Perfume"]),
        "Grocery": (
            0.14,
            450,
            ["Basmati Rice 5kg", "Cold-pressed Oil", "Dry Fruits Pack", "Green Tea", "Organic Honey"],
        ),
        "Sports": (
            0.08,
            2100,
            ["Yoga Mat", "Cricket Bat", "Badminton Racket", "Dumbbell Set", "Cycling Helmet"],
        ),
    }
    channels = ["Website", "Mobile App", "Marketplace", "Store"]
    payments = ["UPI", "Credit Card", "Debit Card", "Cash on Delivery", "Net Banking"]

    n_customers = 1400
    customer_names = _names(n_customers)
    customer_emails = [_email(name, i) for i, name in enumerate(customer_names)]
    # Power-law weights: a small share of customers places most orders.
    weights = rng.pareto(1.3, n_customers) + 0.05
    weights /= weights.sum()

    start, end = date(2024, 1, 1), date(2025, 12, 31)
    days = (end - start).days + 1
    day_weight = np.ones(days)
    for i in range(days):
        d = start + timedelta(days=i)
        if d.month == 11:
            day_weight[i] *= 1.85 if d.year == 2024 else 1.3  # festive peak, weaker in 2025
        if d.month == 10:
            day_weight[i] *= 1.2
        if d.year == 2025 and d.month == 3:
            day_weight[i] *= 0.65  # March 2025 dip
        day_weight[i] *= 1 + 0.25 * (i / days)  # steady growth
    day_weight /= day_weight.sum()

    n = 6200
    rows = []
    city_names, city_p = list(cities), np.array([v[0] for v in cities.values()])
    cat_names, cat_p = list(categories), np.array([v[0] for v in categories.values()])
    for k in range(n):
        d = start + timedelta(days=int(rng.choice(days, p=day_weight)))
        progress = (d - start).days / days
        city = rng.choice(city_names, p=city_p / city_p.sum())
        cat = rng.choice(cat_names, p=cat_p / cat_p.sum())
        base_price = categories[cat][1]
        price = round(base_price * cities[city][1] * rng.lognormal(0, 0.35) / 10) * 10 - 1
        qty = int(rng.choice([1, 1, 1, 2, 2, 3, 4], p=[0.3, 0.2, 0.15, 0.15, 0.1, 0.06, 0.04]))
        discounted = rng.random() < 0.18 + 0.30 * progress  # discount share rises
        disc = int(rng.choice([5, 10, 15, 20, 30])) if discounted else 0
        channel = rng.choice(channels, p=[0.32, 0.30, 0.26, 0.12])
        returned_p = (
            0.05
            + (0.12 if cat == "Fashion" and channel == "Marketplace" else 0)
            + (0.03 if disc >= 20 else 0)
        )
        cust = int(rng.choice(n_customers, p=weights))
        rows.append(
            {
                "Order ID": f"ORD-{100001 + k}",
                "Order Date": d,
                "Customer Name": customer_names[cust],
                "Customer Email": customer_emails[cust],
                "City": city,
                "Category": cat,
                "Product": rng.choice(categories[cat][2]),
                "Channel": channel,
                "Quantity": qty,
                "Unit Price": float(price),
                "Discount %": disc,
                "Revenue": round(qty * price * (1 - disc / 100), 2),
                "Payment Method": rng.choice(payments, p=[0.42, 0.2, 0.14, 0.14, 0.1]),
                "Rating": int(rng.choice([1, 2, 3, 4, 5], p=[0.04, 0.06, 0.18, 0.38, 0.34])),
                "Returned": "Yes" if rng.random() < returned_p else "No",
            }
        )
    df = pd.DataFrame(rows).sort_values("Order Date").reset_index(drop=True)

    # Mess for the cleaning step.
    styles = rng.choice([0, 1, 2], size=len(df), p=[0.8, 0.14, 0.06])
    df["Order Date"] = [_fmt_date(d, s) for d, s in zip(df["Order Date"], styles, strict=True)]
    price_text = [
        f"₹{p:,.0f}" if rng.random() < 0.15 else (f"{p:.0f}" if not np.isnan(p) else "")
        for p in df["Unit Price"]
    ]
    df["Unit Price"] = price_text
    df.loc[rng.random(len(df)) < 0.002, "Unit Price"] = ""
    variants = {
        "Delhi": ["delhi ", "New Delhi", "DELHI"],
        "Bengaluru": ["Bangalore", "bengaluru"],
        "Mumbai": ["Bombay", "mumbai "],
    }
    for city, alts in variants.items():
        idx = df.index[(df["City"] == city) & (rng.random(len(df)) < 0.06)]
        df.loc[idx, "City"] = rng.choice(alts, size=len(idx))
    _blank(df, "City", 0.0015)
    _blank(df, "Rating", 0.09)
    return _add_duplicates(df, 37)


# ── SaaS churn ($) ───────────────────────────────────────────────────────────


def saas_churn() -> pd.DataFrame:
    plans = {"Starter": (0.38, 49), "Growth": (0.32, 149), "Business": (0.2, 399), "Enterprise": (0.1, 1200)}
    regions = ["North America", "Europe", "APAC", "LATAM"]
    industries = ["FinTech", "Healthcare", "Retail", "Education", "Logistics", "Media", "Manufacturing"]
    prefixes = [
        "Blue",
        "Nova",
        "Bright",
        "Peak",
        "Swift",
        "Green",
        "Atlas",
        "Orbit",
        "Lumen",
        "Pixel",
        "Cedar",
        "Harbor",
    ]
    suffixes = [
        "Labs",
        "Systems",
        "Works",
        "Health",
        "Logistics",
        "Learning",
        "Retail",
        "Media",
        "Analytics",
        "Foods",
    ]

    n = 2400
    rows = []
    plan_names, plan_p = list(plans), np.array([v[0] for v in plans.values()])
    for k in range(n):
        plan = rng.choice(plan_names, p=plan_p)
        contract = (
            "Annual"
            if rng.random() < (0.35 if plan == "Starter" else 0.55 if plan != "Enterprise" else 0.85)
            else "Monthly"
        )
        region = rng.choice(regions, p=[0.42, 0.28, 0.2, 0.1])
        seats = int(
            max(
                1,
                rng.lognormal(
                    1.2
                    if plan == "Starter"
                    else 2.2
                    if plan == "Growth"
                    else 3.0
                    if plan == "Business"
                    else 4.0,
                    0.5,
                ),
            )
        )
        mrr = round(plans[plan][1] * (1 + seats / 40) * (0.85 if contract == "Annual" else 1.0), 2)
        tenure = int(rng.integers(1, 48))
        tickets = int(rng.poisson(2.2 if plan != "Enterprise" else 3.5))
        adoption = float(np.clip(rng.normal(58 if contract == "Annual" else 46, 18), 3, 100))
        last_login = int(rng.exponential(6 if adoption > 50 else 14))
        logit = (
            -2.6
            + (1.45 if contract == "Monthly" else 0)
            + 0.22 * max(0, tickets - 4)
            - 0.028 * (adoption - 50)
            + (0.35 if region == "APAC" else 0)
            - (0.9 if plan == "Enterprise" else 0)
            - 0.02 * tenure
            + 0.03 * min(last_login, 30)
        )
        churned = rng.random() < 1 / (1 + np.exp(-logit))
        nps = int(
            np.clip(round(rng.normal(7.4 - (2.2 if churned else 0) - 0.15 * max(0, tickets - 3), 1.8)), 0, 10)
        )
        company = f"{rng.choice(prefixes)} {rng.choice(suffixes)}"
        contact = rng.choice(FIRST).lower()
        signup = date(2025, 12, 1) - timedelta(days=30 * tenure + int(rng.integers(0, 28)))
        rows.append(
            {
                "Customer ID": f"CUS-{50001 + k}",
                "Company": company,
                "Contact Email": f"{contact}@{company.lower().replace(' ', '')}.example",
                "Signup Date": signup.isoformat(),
                "Plan": plan,
                "Contract": contract,
                "Region": region,
                "Industry": rng.choice(industries),
                "Seats": seats,
                "MRR (USD)": mrr,
                "Tenure (months)": tenure,
                "Support Tickets (90d)": tickets,
                "Days Since Last Login": last_login,
                "Feature Adoption %": round(adoption, 1),
                "NPS": nps,
                "Churned": "Yes" if churned else "No",
            }
        )
    df = pd.DataFrame(rows)
    idx = df.index[rng.random(len(df)) < 0.08]
    df.loc[idx, "Industry"] = df.loc[idx, "Industry"].str.lower()
    _blank(df, "NPS", 0.14)
    _blank(df, "Industry", 0.01)
    return _add_duplicates(df, 12)


# ── Marketing campaigns ($) ──────────────────────────────────────────────────


def marketing_campaigns() -> pd.DataFrame:
    channels = {
        # cpm, ctr, lead rate, conversion rate, avg order
        "Google Search": (28, 0.045, 0.04, 0.18, 240),
        "Meta Ads": (9, 0.012, 0.05, 0.125, 180),
        "LinkedIn": (45, 0.008, 0.10, 0.20, 620),
        "Email": (2, 0.035, 0.02, 0.08, 210),
        "YouTube": (12, 0.006, 0.05, 0.14, 200),
        "Influencer": (18, 0.009, 0.04, 0.12, 190),
    }
    regions = ["North", "South", "East", "West"]
    rows = []
    week = date(2024, 7, 1)
    while week <= date(2025, 11, 24):
        for channel, (cpm, ctr, lead_rate, conv_rate, aov) in channels.items():
            for audience in ("New", "Retargeting"):
                region = rng.choice(regions)
                spend = float(rng.lognormal(np.log(900 if channel != "Email" else 150), 0.4))
                if week.month in (10, 11):
                    spend *= 1.4
                impressions = int(spend / cpm * 1000 * rng.lognormal(0, 0.15))
                clicks = int(impressions * ctr * rng.lognormal(0, 0.2))
                leads = int(clicks * lead_rate * rng.lognormal(0, 0.25))
                boost = 2.0 if audience == "Retargeting" else 1.0
                conversions = int(leads * min(0.9, conv_rate * boost) * rng.lognormal(0, 0.25))
                revenue = round(conversions * aov * rng.lognormal(0, 0.2), 2)
                if channel == "Meta Ads" and week == date(2025, 8, 11):
                    spend *= 6  # anomaly: runaway spend, no return
                    conversions, revenue = 0, 0.0
                rows.append(
                    {
                        "Week Starting": week.isoformat(),
                        "Campaign": f"{channel.split()[0]} {audience} {week.strftime('%b %Y')}",
                        "Channel": channel,
                        "Audience": audience,
                        "Region": region,
                        "Spend": round(spend, 2),
                        "Impressions": impressions,
                        "Clicks": clicks,
                        "Leads": leads,
                        "Conversions": conversions,
                        "Revenue": revenue,
                    }
                )
        week += timedelta(days=7)
    df = pd.DataFrame(rows)
    df["Spend"] = [f"${s:,.2f}" if rng.random() < 0.2 else f"{s:.2f}" for s in df["Spend"]]
    idx = df.index[(df["Channel"] == "Google Search") & (rng.random(len(df)) < 0.1)]
    df.loc[idx, "Channel"] = "google search"
    _blank(df, "Conversions", 0.01)
    return _add_duplicates(df, 9)


# ── HR attrition (₹, personal data heavy) ────────────────────────────────────


def hr_attrition() -> pd.DataFrame:
    departments = {
        "Sales": (0.28, ["Sales Executive", "Account Manager", "Sales Lead"], 62000),
        "Engineering": (0.3, ["Software Engineer", "QA Engineer", "Engineering Manager"], 115000),
        "Operations": (0.18, ["Operations Analyst", "Supply Planner", "Ops Manager"], 58000),
        "Customer Support": (0.14, ["Support Associate", "Support Lead"], 38000),
        "Finance": (0.05, ["Accountant", "Financial Analyst"], 72000),
        "HR": (0.05, ["HR Generalist", "Recruiter"], 55000),
    }
    locations = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad", "Pune"]
    n = 1250
    names = _names(n)
    rows = []
    dept_names, dept_p = list(departments), np.array([v[0] for v in departments.values()])
    for k in range(n):
        dept = rng.choice(dept_names, p=dept_p)
        role = rng.choice(departments[dept][1])
        years = float(np.clip(rng.exponential(4), 0.2, 25))
        hire = date(2025, 12, 1) - timedelta(days=int(years * 365))
        salary = round(departments[dept][2] * (1 + years * 0.06) * rng.lognormal(0, 0.18) / 100) * 100
        overtime = rng.random() < (0.45 if dept in ("Sales", "Customer Support") else 0.25)
        hours = round(float(rng.normal(52 if overtime else 43, 3)), 1)
        satisfaction = int(np.clip(round(rng.normal(3.6 - (0.6 if overtime else 0), 0.9)), 1, 5))
        since_promo = int(min(years, rng.integers(0, 7)))
        distance = int(rng.integers(1, 35))
        logit = (
            -2.8
            + (1.25 if overtime else 0)
            - 0.55 * (satisfaction - 3)
            + (0.7 if since_promo >= 4 else 0)
            + (0.5 if dept == "Sales" else 0)
            - 0.08 * min(years, 10)
            + 0.02 * distance
        )
        left = rng.random() < 1 / (1 + np.exp(-logit))
        letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        pan = (
            "".join(rng.choice(list(letters), 5))
            + f"{int(rng.integers(1000, 9999))}"
            + rng.choice(list(letters))
        )
        rows.append(
            {
                "Employee ID": f"EMP{10001 + k}",
                "Full Name": names[k],
                "Work Email": _email(names[k], k, "company.example"),
                "Mobile Number": f"+91 {int(rng.integers(70000, 99999))} {int(rng.integers(10000, 99999))}",
                "PAN Number": pan,
                "Department": dept,
                "Job Role": role,
                "Location": rng.choice(locations),
                "Hire Date": hire.isoformat(),
                "Monthly Salary (INR)": salary,
                "Overtime": "Yes" if overtime else "No",
                "Avg Weekly Hours": hours,
                "Satisfaction (1-5)": satisfaction,
                "Years Since Last Promotion": since_promo,
                "Manager Rating (1-5)": int(np.clip(round(rng.normal(3.7, 0.8)), 1, 5)),
                "Training Hours (last year)": int(rng.integers(0, 60)),
                "Commute Distance (km)": distance,
                "Sick Leave Days": int(rng.poisson(4)),
                "Attrition": "Yes" if left else "No",
            }
        )
    df = pd.DataFrame(rows)
    idx = df.index[(df["Department"] == "Sales") & (rng.random(len(df)) < 0.07)]
    df.loc[idx, "Department"] = rng.choice(["sales", "Sales "], size=len(idx))
    _blank(df, "Satisfaction (1-5)", 0.05)
    return _add_duplicates(df, 6)


GENERATORS = {
    "retail_sales": retail_sales,
    "saas_churn": saas_churn,
    "marketing_campaigns": marketing_campaigns,
    "hr_attrition": hr_attrition,
}


def main() -> None:
    for name, build in GENERATORS.items():
        df = build()
        df.to_csv(OUT / f"{name}.csv", index=False)
        print(f"{name}: {len(df):,} rows × {len(df.columns)} columns")


if __name__ == "__main__":
    main()
