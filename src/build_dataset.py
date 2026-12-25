#!/usr/bin/env python3
"""Build the full demo database: Session 1 `customers` + plans/usage/tickets.

Tables
------
customers       IBM Telco Customer Churn sample (7,043 rows), loaded exactly
                as in Session 1 (src/load_and_profile.py), plus a derived
                `plan_id` column. All Session-1 ground-truth queries return
                identical results against this table.
plans           9-row plan catalog (Contract x InternetService). Base prices
                are the median MonthlyCharges of customers on each combo,
                computed from the sample itself.
usage_monthly   SYNTHETIC monthly usage (data GB, voice minutes, SMS,
                overage charges), generated with a fixed seed and documented
                correlation rules (see data/schema_notes.md).
support_tickets SYNTHETIC support tickets, fixed seed, ticket propensity
                correlated with known churn-risk factors in the sample.

Usage:
    python src/build_dataset.py            # downloads the CSV if missing
    python src/build_dataset.py --csv path.csv

Output: data/telecom.db + data/schema_notes.md (extended).
Everything is deterministic: seed 42 everywhere, so evals are reproducible.
"""

import argparse
import random
import sqlite3
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import load_and_profile as s1  # Session 1 loader (kept as the source of truth)

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
SEED = 42

CONTRACTS = ["Month-to-month", "One year", "Two year"]
INTERNETS = ["DSL", "Fiber optic", "No"]
# Data allowance per internet type (GB/month); None = unlimited.
DATA_ALLOWANCE = {"Fiber optic": None, "DSL": 500, "No": 0}
PLAN_NAMES = {
    ("Month-to-month", "DSL"): "Flex DSL",
    ("Month-to-month", "Fiber optic"): "Flex Fiber",
    ("Month-to-month", "No"): "Flex Voice",
    ("One year", "DSL"): "Value DSL 12",
    ("One year", "Fiber optic"): "Value Fiber 12",
    ("One year", "No"): "Value Voice 12",
    ("Two year", "DSL"): "Premier DSL 24",
    ("Two year", "Fiber optic"): "Premier Fiber 24",
    ("Two year", "No"): "Premier Voice 24",
}


def build_plans(con):
    """Create plans table; price = median MonthlyCharges of the combo."""
    con.execute(
        "CREATE TABLE plans (plan_id INTEGER PRIMARY KEY, plan_name TEXT, "
        "contract_type TEXT, internet_service TEXT, base_monthly_price REAL, "
        "data_allowance_gb INTEGER)"
    )
    plan_id = {}
    rows = []
    pid = 0
    for contract in CONTRACTS:
        for internet in INTERNETS:
            pid += 1
            charges = [r[0] for r in con.execute(
                "SELECT MonthlyCharges FROM customers "
                "WHERE Contract = ? AND InternetService = ?",
                (contract, internet))]
            price = round(statistics.median(charges), 2) if charges else 0.0
            plan_id[(contract, internet)] = pid
            rows.append((pid, PLAN_NAMES[(contract, internet)], contract,
                         internet, price, DATA_ALLOWANCE[internet]))
    con.executemany("INSERT INTO plans VALUES (?,?,?,?,?,?)", rows)
    # Derived plan_id on customers (does not affect Session-1 queries).
    con.execute("ALTER TABLE customers ADD COLUMN plan_id INTEGER")
    for (contract, internet), pid in plan_id.items():
        con.execute(
            "UPDATE customers SET plan_id = ? WHERE Contract = ? AND InternetService = ?",
            (pid, contract, internet))
    return plan_id


def build_usage(con, rng):
    """Synthetic monthly usage. months_ago: 0 = most recent month."""
    con.execute(
        "CREATE TABLE usage_monthly (customerID TEXT, months_ago INTEGER, "
        "data_gb REAL, voice_minutes INTEGER, sms_count INTEGER, "
        "overage_charges REAL)"
    )
    customers = con.execute(
        "SELECT customerID, InternetService, MultipleLines, StreamingTV, "
        "StreamingMovies, tenure, Churn FROM customers ORDER BY customerID"
    ).fetchall()
    base_data = {"Fiber optic": (280, 90), "DSL": (110, 45), "No": (2.5, 2)}
    rows = []
    for cid, internet, multi, stv, smov, tenure, churn in customers:
        months = max(1, min(int(tenure), 12))
        mu, sd = base_data[internet]
        if stv == "Yes" or smov == "Yes":
            mu *= 1.25
        voice_mu = 420 if multi == "Yes" else 260
        for m in range(months):
            factor = 1.0
            if churn == "Yes":
                # Usage decays toward the churn month (months_ago=0).
                factor = 0.55 + 0.45 * (m / 11.0)
            data_gb = max(0.0, rng.gauss(mu * factor, sd))
            voice = max(0, int(rng.gauss(voice_mu * factor, 90)))
            sms = max(0, int(rng.gauss(55 * factor, 25)))
            overage = 0.0
            if internet == "DSL" and data_gb > 200:
                overage = round((data_gb - 200) * 0.10, 2)
            rows.append((cid, m, round(data_gb, 1), voice, sms, overage))
    con.executemany("INSERT INTO usage_monthly VALUES (?,?,?,?,?,?)", rows)
    return len(rows)


def build_tickets(con, rng):
    """Synthetic support tickets correlated with churn-risk factors."""
    con.execute(
        "CREATE TABLE support_tickets (ticket_id INTEGER PRIMARY KEY, "
        "customerID TEXT, months_ago INTEGER, category TEXT, priority TEXT, "
        "resolved_hours REAL, satisfaction_score INTEGER)"
    )
    customers = con.execute(
        "SELECT customerID, Contract, InternetService, TechSupport, "
        "PaymentMethod, MonthlyCharges, tenure, Churn FROM customers "
        "ORDER BY customerID"
    ).fetchall()
    rows = []
    tid = 0
    for cid, contract, internet, tech, pay, monthly, tenure, churn in customers:
        p = 0.16
        if contract == "Month-to-month":
            p += 0.14
        if internet == "Fiber optic":
            p += 0.09
        if tech == "No":
            p += 0.09
        if pay == "Electronic check":
            p += 0.06
        if monthly > 80:
            p += 0.06
        if tenure < 12:
            p += 0.06
        if churn == "Yes":
            p += 0.20
        p = min(p, 0.82)
        n = 0
        while n < 6 and rng.random() < p:
            n += 1
        for _ in range(n):
            tid += 1
            weights = {"billing": 30, "network": 25, "device": 15,
                       "account": 15, "plan_change": 15}
            if internet == "Fiber optic":
                weights["network"] += 12
            if pay == "Electronic check":
                weights["billing"] += 12
            category = rng.choices(list(weights), weights=list(weights.values()))[0]
            priority = rng.choices(
                ["low", "medium", "high", "critical"], weights=[45, 35, 15, 5])[0]
            hours_range = {"critical": (2, 8), "high": (6, 24),
                           "medium": (12, 72), "low": (24, 168)}[priority]
            resolved = round(rng.uniform(*hours_range), 1)
            if rng.random() < 0.15:
                satisfaction = None  # no survey response
            else:
                base = 5 if resolved <= 12 else 4 if resolved <= 36 else 3 if resolved <= 96 else 2
                if churn == "Yes":
                    base -= 1
                satisfaction = max(1, min(5, base + rng.choice([-1, 0, 0, 1])))
            rows.append((tid, cid, rng.randint(0, 11), category, priority,
                         resolved, satisfaction))
    con.executemany("INSERT INTO support_tickets VALUES (?,?,?,?,?,?,?)", rows)
    return len(rows)


def write_schema_notes(con, cleaning_notes, usage_rows, ticket_rows):
    lines = ["# Schema notes — telecom.db", ""]
    lines.append("Built by `src/build_dataset.py` (seed 42, deterministic). "
                 "`customers` is the published IBM Telco Customer Churn sample "
                 "loaded by the Session 1 script; `usage_monthly` and "
                 "`support_tickets` are synthetic extensions generated for "
                 "this demo — they are NOT real customer records.")
    lines.append("")
    for table in ("customers", "plans", "usage_monthly", "support_tickets"):
        (n,) = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
        cols = [r[1] for r in con.execute(f"PRAGMA table_info({table})")]
        lines.append(f"## `{table}` — {n:,} rows")
        lines.append("")
        lines.append("Columns: " + ", ".join(f"`{c}`" for c in cols))
        lines.append("")
    lines.append("## Synthetic generation rules (usage_monthly)")
    lines.append("")
    lines.append("- One row per customer per month for min(tenure, 12) months "
                 "(tenure 0 → 1 partial month). `months_ago` 0 = most recent.")
    lines.append("- Base data GB ~ Normal(mean, sd): Fiber (280, 90), DSL (110, 45), "
                 "No internet (2.5, 2). Streaming TV/movies multiply mean by 1.25.")
    lines.append("- Churned customers decay toward the churn month: factor "
                 "0.55 + 0.45 × (months_ago / 11).")
    lines.append("- Voice minutes mean 420 with MultipleLines, else 260. "
                 "SMS mean 55. Overage: DSL only, $0.10/GB above a 200 GB soft cap.")
    lines.append("")
    lines.append("## Synthetic generation rules (support_tickets)")
    lines.append("")
    lines.append("- Ticket propensity starts at 0.16 and rises with churn-risk "
                 "factors: month-to-month +0.14, fiber +0.09, no tech support "
                 "+0.09, electronic check +0.06, MonthlyCharges > $80 +0.06, "
                 "tenure < 12 +0.06, churned +0.20 (capped 0.82; max 6 tickets).")
    lines.append("- Categories: billing/network/device/account/plan_change; "
                 "fiber shifts weight to network, electronic check to billing.")
    lines.append("- Resolution hours by priority: critical 2–8, high 6–24, "
                 "medium 12–72, low 24–168. Satisfaction 1–5 falls as "
                 "resolution time rises and is lower for churned customers; "
                 "15% have no survey response (NULL).")
    lines.append("")
    lines.append("## Cleaning choices inherited from Session 1")
    lines.append("")
    for note in cleaning_notes:
        lines.append(f"- {note}")
    lines.append("- `plan_id` added to customers via (Contract, InternetService); "
                 "Session-1 ground-truth queries are unaffected.")
    lines.append("")
    lines.append(f"Generated rows: usage_monthly {usage_rows:,}, "
                 f"support_tickets {ticket_rows:,}.")
    lines.append("")
    (DATA_DIR / "schema_notes.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", default=None, help="path to a local CSV")
    args = parser.parse_args()
    DATA_DIR.mkdir(exist_ok=True)

    csv_path = s1.ensure_csv(args.csv)
    columns, rows = s1.load_rows(csv_path)
    cleaning_notes = s1.clean(rows)

    db_path = DATA_DIR / "telecom.db"
    if db_path.exists():
        db_path.unlink()
    con = sqlite3.connect(db_path)
    col_defs = []
    for col in columns:
        if col in ("MonthlyCharges", "TotalCharges"):
            col_defs.append(f'"{col}" REAL')
        elif col in ("tenure", "SeniorCitizen"):
            col_defs.append(f'"{col}" INTEGER')
        else:
            col_defs.append(f'"{col}" TEXT')
    con.execute(f"CREATE TABLE customers ({', '.join(col_defs)})")
    placeholders = ", ".join("?" for _ in columns)
    con.executemany(
        f"INSERT INTO customers VALUES ({placeholders})",
        [[row[col] for col in columns] for row in rows],
    )
    con.commit()

    rng = random.Random(SEED)
    build_plans(con)
    usage_rows = build_usage(con, rng)
    ticket_rows = build_tickets(con, rng)
    con.execute("CREATE INDEX idx_usage_customer ON usage_monthly(customerID)")
    con.execute("CREATE INDEX idx_tickets_customer ON support_tickets(customerID)")
    con.commit()

    write_schema_notes(con, cleaning_notes, usage_rows, ticket_rows)

    (n,) = con.execute("SELECT COUNT(*) FROM customers").fetchone()
    (churned,) = con.execute("SELECT COUNT(*) FROM customers WHERE Churn='Yes'").fetchone()
    print(f"customers: {n} rows, {churned} churned (expect 7043 / 1869)")
    for t in ("plans", "usage_monthly", "support_tickets"):
        (c,) = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()
        print(f"{t}: {c:,} rows")
    # Session-1 ground truth must be identical on the extended DB.
    for title, sql in s1.GROUND_TRUTH_QUERIES:
        print(title, "->", con.execute(sql).fetchall())
    con.close()
    print(f"Wrote {db_path} and data/schema_notes.md")


if __name__ == "__main__":
    main()
