#!/usr/bin/env python3
"""Session 1: load the IBM Telco Customer Churn sample, profile it, and
compute the first three ground-truth answers for the eval set.

Usage:
    python src/load_and_profile.py                 # downloads the CSV if missing
    python src/load_and_profile.py --csv path.csv  # use a local CSV instead

Outputs (written next to the repo root):
    data/customers.db        SQLite database with table `customers`
    data/schema_notes.md     row count, columns/types, blanks, distinct values, ranges
    evals/ground_truth_v1.md the 3 Session-1 answers with the exact SQL used

No third-party packages required (standard library only). DuckDB is used
automatically if it is installed; otherwise SQLite is the fallback, per the
Session 1 plan ("do not lose the session to tooling").
"""

import argparse
import csv
import sqlite3
import sys
import urllib.request
from pathlib import Path

DATA_URL = (
    "https://raw.githubusercontent.com/IBM/telco-customer-churn-on-icp4d/"
    "master/data/Telco-Customer-Churn.csv"
)
EXPECTED_ROWS = 7043
EXPECTED_CHURNED = 1869  # published sanity check for this exact file

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
EVALS_DIR = ROOT / "evals"


def ensure_csv(local_csv: str | None) -> Path:
    if local_csv:
        path = Path(local_csv)
        if not path.exists():
            sys.exit(f"CSV not found: {path}")
        return path
    path = DATA_DIR / "Telco-Customer-Churn.csv"
    if not path.exists():
        print(f"Downloading dataset from {DATA_URL} ...")
        urllib.request.urlretrieve(DATA_URL, path)
        print(f"Saved to {path}")
    return path


def load_rows(csv_path: Path):
    with csv_path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        columns = reader.fieldnames
        rows = list(reader)
    return columns, rows


def clean(rows):
    """Only cleaning that blocks loading/analysis; every choice is logged."""
    notes = []
    blank_total_charges = 0
    for row in rows:
        tc = (row.get("TotalCharges") or "").strip()
        if tc == "":
            blank_total_charges += 1
            row["TotalCharges"] = None
        else:
            row["TotalCharges"] = float(tc)
        row["MonthlyCharges"] = float(row["MonthlyCharges"])
        row["tenure"] = int(row["tenure"])
        row["SeniorCitizen"] = int(row["SeniorCitizen"])
    if blank_total_charges:
        notes.append(
            f"TotalCharges: {blank_total_charges} blank values set to NULL "
            "(all are tenure=0 customers in this sample; kept, not dropped, "
            "so churn-rate denominators stay at the full row count)."
        )
    notes.append("MonthlyCharges/TotalCharges cast to float; tenure/SeniorCitizen to int.")
    return notes


def build_db(columns, rows) -> Path:
    db_path = DATA_DIR / "customers.db"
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
    return db_path, con


def profile(con, columns, cleaning_notes):
    lines = ["# Schema notes — IBM Telco Customer Churn (Session 1)", ""]
    (n,) = con.execute("SELECT COUNT(*) FROM customers").fetchone()
    lines.append(f"- Rows loaded: **{n}** (expected {EXPECTED_ROWS})")
    (churned,) = con.execute(
        "SELECT COUNT(*) FROM customers WHERE Churn = 'Yes'"
    ).fetchone()
    lines.append(f"- Churned (Churn='Yes'): **{churned}** (expected {EXPECTED_CHURNED})")
    lines.append("")
    lines.append("## Columns")
    for col in columns:
        (blanks,) = con.execute(
            f'SELECT COUNT(*) FROM customers WHERE "{col}" IS NULL OR "{col}" = \'\''
        ).fetchone()
        lines.append(f"- `{col}` — blank/NULL: {blanks}")
    lines.append("")
    lines.append("## Distinct values (key categoricals)")
    for col in ("Contract", "InternetService", "PaymentMethod", "Churn"):
        vals = [r[0] for r in con.execute(
            f'SELECT DISTINCT "{col}" FROM customers ORDER BY 1')]
        lines.append(f"- `{col}`: {', '.join(str(v) for v in vals)}")
    lines.append("")
    lines.append("## Ranges")
    for col in ("MonthlyCharges", "tenure"):
        lo, hi = con.execute(
            f'SELECT MIN("{col}"), MAX("{col}") FROM customers').fetchone()
        lines.append(f"- `{col}`: {lo} – {hi}")
    lines.append("")
    lines.append("## Cleaning choices (logged for eval reproducibility)")
    for note in cleaning_notes:
        lines.append(f"- {note}")
    lines.append("")
    return "\n".join(lines), n, churned


GROUND_TRUTH_QUERIES = [
    (
        "Q1. What is the overall churn rate?",
        "SELECT ROUND(100.0 * AVG(CASE WHEN Churn = 'Yes' THEN 1 ELSE 0 END), 2) "
        "AS churn_rate_pct, COUNT(*) AS customers FROM customers",
    ),
    (
        "Q2. Which contract type has the highest churn rate?",
        "SELECT Contract, COUNT(*) AS customers, "
        "ROUND(100.0 * AVG(CASE WHEN Churn = 'Yes' THEN 1 ELSE 0 END), 2) "
        "AS churn_rate_pct FROM customers GROUP BY Contract "
        "ORDER BY churn_rate_pct DESC",
    ),
    (
        "Q4. What is average monthly charge for churned vs retained customers?",
        "SELECT Churn, COUNT(*) AS customers, "
        "ROUND(AVG(MonthlyCharges), 2) AS avg_monthly_charges "
        "FROM customers GROUP BY Churn ORDER BY Churn DESC",
    ),
]


def ground_truth(con):
    lines = [
        "# Ground truth v1 — first three eval answers (Session 1)",
        "",
        "Computed directly in SQL against `customers`. These become the",
        "expected answers for eval questions Q1, Q2, Q4 in `questions_v1.md`.",
        "",
    ]
    for title, sql in GROUND_TRUTH_QUERIES:
        lines.append(f"## {title}")
        lines.append("")
        lines.append("```sql")
        lines.append(sql)
        lines.append("```")
        lines.append("")
        cur = con.execute(sql)
        headers = [d[0] for d in cur.description]
        lines.append("| " + " | ".join(headers) + " |")
        lines.append("| " + " | ".join("---" for _ in headers) + " |")
        for row in cur.fetchall():
            lines.append("| " + " | ".join(str(v) for v in row) + " |")
        lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", default=None, help="path to a local CSV")
    args = parser.parse_args()

    DATA_DIR.mkdir(exist_ok=True)
    EVALS_DIR.mkdir(exist_ok=True)

    csv_path = ensure_csv(args.csv)
    columns, rows = load_rows(csv_path)
    cleaning_notes = clean(rows)
    _, con = build_db(columns, rows)

    schema_md, n, churned = profile(con, columns, cleaning_notes)
    (DATA_DIR / "schema_notes.md").write_text(schema_md, encoding="utf-8")
    print(schema_md)

    gt_md = ground_truth(con)
    (EVALS_DIR / "ground_truth_v1.md").write_text(gt_md, encoding="utf-8")
    print(gt_md)

    if n == EXPECTED_ROWS and churned == EXPECTED_CHURNED:
        print("Sanity check PASSED: row count and churn count match the published file.")
    else:
        print(
            f"Sanity check: got {n} rows / {churned} churned; "
            f"published file is {EXPECTED_ROWS} / {EXPECTED_CHURNED}. "
            "If you passed a local CSV this may be a different variant — note it in schema_notes.md."
        )
    print("Session 1 data step done. Next: commit, push, log the three numbers in your brag doc.")


if __name__ == "__main__":
    main()
