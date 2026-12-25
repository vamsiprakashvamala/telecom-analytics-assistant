"""Schema metadata shared by the SQL generator, guardrails, and API.

Single source of truth for tables, columns, dimension/metric registries.
The guardrails derive their allowlists from TABLES; the SQL generator
composes queries from DIMENSIONS/METRICS; the API serves describe_schema().
"""

TABLES = {
    "customers": {
        "description": "One row per customer (IBM Telco Customer Churn sample).",
        "columns": {
            "customerID": "TEXT — anonymized customer id (aggregate use only)",
            "gender": "TEXT — Female/Male",
            "SeniorCitizen": "INTEGER — 1 if senior citizen else 0",
            "Partner": "TEXT — Yes/No",
            "Dependents": "TEXT — Yes/No",
            "tenure": "INTEGER — months with the company",
            "PhoneService": "TEXT — Yes/No",
            "MultipleLines": "TEXT — Yes/No/No phone service",
            "InternetService": "TEXT — DSL/Fiber optic/No",
            "OnlineSecurity": "TEXT — Yes/No/No internet service",
            "OnlineBackup": "TEXT — Yes/No/No internet service",
            "DeviceProtection": "TEXT — Yes/No/No internet service",
            "TechSupport": "TEXT — Yes/No/No internet service",
            "StreamingTV": "TEXT — Yes/No/No internet service",
            "StreamingMovies": "TEXT — Yes/No/No internet service",
            "Contract": "TEXT — Month-to-month/One year/Two year",
            "PaperlessBilling": "TEXT — Yes/No",
            "PaymentMethod": "TEXT — Electronic check/Mailed check/Bank transfer (automatic)/Credit card (automatic)",
            "MonthlyCharges": "REAL — current monthly bill in USD",
            "TotalCharges": "REAL — lifetime billed USD (NULL for tenure 0)",
            "Churn": "TEXT — Yes/No",
            "plan_id": "INTEGER — FK to plans.plan_id",
        },
    },
    "plans": {
        "description": "Plan catalog: contract x internet service (9 plans).",
        "columns": {
            "plan_id": "INTEGER — primary key",
            "plan_name": "TEXT — e.g. Flex Fiber",
            "contract_type": "TEXT — matches customers.Contract",
            "internet_service": "TEXT — matches customers.InternetService",
            "base_monthly_price": "REAL — median MonthlyCharges of plan members",
            "data_allowance_gb": "INTEGER — monthly GB allowance (NULL = unlimited)",
        },
    },
    "usage_monthly": {
        "description": "Synthetic monthly usage per customer (months_ago 0 = latest).",
        "columns": {
            "customerID": "TEXT — FK to customers.customerID",
            "months_ago": "INTEGER — 0..11, 0 = most recent month",
            "data_gb": "REAL — data used in GB",
            "voice_minutes": "INTEGER — voice minutes used",
            "sms_count": "INTEGER — SMS messages",
            "overage_charges": "REAL — overage billed in USD",
        },
    },
    "support_tickets": {
        "description": "Synthetic support tickets (one row per ticket).",
        "columns": {
            "ticket_id": "INTEGER — primary key",
            "customerID": "TEXT — FK to customers.customerID",
            "months_ago": "INTEGER — 0..11, 0 = most recent month",
            "category": "TEXT — billing/network/device/account/plan_change",
            "priority": "TEXT — low/medium/high/critical",
            "resolved_hours": "REAL — hours to resolve",
            "satisfaction_score": "INTEGER — 1..5 (NULL = no survey response)",
        },
    },
}

# Columns that may only be used in aggregates/joins, never dumped per-row.
PII_COLUMNS = {"customerID"}

ALLOWED_TABLES = set(TABLES)
ALLOWED_COLUMNS = set()
for _t in TABLES.values():
    ALLOWED_COLUMNS.update(_t["columns"])

TENURE_BUCKET_EXPR = (
    "CASE WHEN tenure <= 12 THEN '0-12' WHEN tenure <= 24 THEN '13-24' "
    "WHEN tenure <= 48 THEN '25-48' ELSE '49+' END"
)
TENURE_BUCKET_ORDER = (
    "CASE tenure_bucket WHEN '0-12' THEN 1 WHEN '13-24' THEN 2 "
    "WHEN '25-48' THEN 3 ELSE 4 END"
)

# Dimension registry: key -> (label, [select exprs], [group exprs], aliases)
# select exprs are "expr AS alias" strings; group exprs are raw expressions.
DIMENSIONS = {
    "contract": ("contract type", ["Contract AS contract"], ["Contract"],
                 ["contract type", "contract"]),
    "internet_service": ("internet service",
                         ["InternetService AS internet_service"],
                         ["InternetService"],
                         ["internet service", "internet type", "internet"]),
    "payment_method": ("payment method",
                       ["PaymentMethod AS payment_method"], ["PaymentMethod"],
                       ["payment method", "payment type"]),
    "tenure_bucket": ("tenure bucket",
                      [f"{TENURE_BUCKET_EXPR} AS tenure_bucket"],
                      [TENURE_BUCKET_EXPR],
                      ["tenure bucket", "tenure cohort", "tenure"]),
    "churn_status": ("churn status", ["Churn AS churn"], ["Churn"],
                     ["churned vs retained", "churned or retained",
                      "churned and retained", "churn status", "churned vs",
                      "vs retained", "retained customers"]),
    "tech_support": ("tech support", ["TechSupport AS tech_support"],
                     ["TechSupport"], ["tech support"]),
    "paperless_billing": ("paperless billing",
                          ["PaperlessBilling AS paperless_billing"],
                          ["PaperlessBilling"], ["paperless billing"]),
    "multiple_lines": ("multiple lines", ["MultipleLines AS multiple_lines"],
                       ["MultipleLines"], ["multiple lines"]),
    "senior_citizen": ("senior citizen",
                       ["CASE WHEN SeniorCitizen = 1 THEN 'Senior' ELSE 'Non-senior' END AS senior_citizen"],
                       ["SeniorCitizen"], ["senior citizen", "senior citizens", "seniors"]),
    "gender": ("gender", ["gender AS gender"], ["gender"], ["gender"]),
    "partner": ("partner status", ["Partner AS partner"], ["Partner"],
                ["partner"]),
    "dependents": ("dependents", ["Dependents AS dependents"], ["Dependents"],
                   ["dependents"]),
    "phone_service": ("phone service", ["PhoneService AS phone_service"],
                      ["PhoneService"], ["phone service"]),
    "online_security": ("online security",
                        ["OnlineSecurity AS online_security"], ["OnlineSecurity"],
                        ["online security"]),
    "online_backup": ("online backup", ["OnlineBackup AS online_backup"],
                      ["OnlineBackup"], ["online backup"]),
    "device_protection": ("device protection",
                          ["DeviceProtection AS device_protection"],
                          ["DeviceProtection"], ["device protection"]),
    "streaming_tv": ("streaming TV", ["StreamingTV AS streaming_tv"],
                     ["StreamingTV"], ["streaming tv"]),
    "streaming_movies": ("streaming movies",
                         ["StreamingMovies AS streaming_movies"],
                         ["StreamingMovies"], ["streaming movies"]),
    "segment": ("segment (contract x internet)",
                ["Contract AS contract", "InternetService AS internet_service"],
                ["Contract", "InternetService"],
                ["segment", "segments", "contract and internet",
                 "contract x internet", "contract × internet"]),
    "plan": ("plan", ["p.plan_name AS plan"], ["p.plan_name"],
             ["plan", "plans"]),
    "ticket_category": ("ticket category",
                        ["t.category AS ticket_category"], ["t.category"],
                        ["ticket category", "category of ticket", "category"]),
    "ticket_priority": ("ticket priority",
                        ["t.priority AS ticket_priority"], ["t.priority"],
                        ["ticket priority", "priority"]),
    "months_ago": ("month", ["u.months_ago AS months_ago"], ["u.months_ago"],
                   ["over time", "trend", "by month", "monthly trend"]),
}

# Metric registry: key -> (label, sql fragment, unit, aliases, doc_id)
METRICS = {
    "churn_rate": ("churn rate",
                   "ROUND(100.0 * AVG(CASE WHEN Churn = 'Yes' THEN 1 ELSE 0 END), 2)",
                   "percent",
                   ["churn rate", "churn percentage", "attrition rate",
                    "churned share", "percentage churn", "percent churn",
                    "churn", "churns", "churned"],
                   "churn_rate"),
    "churn_count": ("churned customers",
                    "SUM(CASE WHEN Churn = 'Yes' THEN 1 ELSE 0 END)",
                    "customers",
                    ["how many customers churned", "customers churned",
                     "number of churned", "churn count", "how many churned"],
                    "churn_rate"),
    "customer_count": ("customers", "COUNT(*)", "customers",
                       ["how many customers", "number of customers",
                        "customer count", "total customers"],
                       "churn_rate"),
    "arpu": ("ARPU (avg monthly charge)", "ROUND(AVG(MonthlyCharges), 2)",
             "usd",
             ["arpu", "average revenue per user", "average monthly charge",
              "avg monthly charge", "average monthly charges",
              "average monthly bill", "monthly bill", "pay per month",
              "pay monthly", "monthly payment"],
             "arpu"),
    "monthly_revenue": ("monthly revenue", "ROUND(SUM(MonthlyCharges), 2)",
                        "usd",
                        ["monthly revenue", "total monthly revenue",
                         "total revenue", "revenue"],
                        "arpu"),
    "revenue_at_risk": ("revenue at risk",
                        "ROUND(SUM(CASE WHEN Churn = 'Yes' THEN MonthlyCharges ELSE 0 END), 2)",
                        "usd",
                        ["revenue at risk", "at-risk revenue", "lost revenue",
                         "revenue lost"],
                        "revenue_at_risk"),
    "avg_tenure": ("average tenure (months)", "ROUND(AVG(tenure), 1)",
                   "months", ["average tenure", "avg tenure"], "tenure_cohorts"),
    "ticket_count": ("support tickets", "COUNT(t.ticket_id)", "tickets",
                     ["how many tickets", "ticket count", "number of tickets",
                      "support tickets", "tickets"],
                     "support_tickets"),
    "tickets_per_customer": ("tickets per customer",
                             "ROUND(COUNT(t.ticket_id) * 1.0 / COUNT(DISTINCT c.customerID), 2)",
                             "per_customer",
                             ["tickets per customer", "tickets per user"],
                             "support_tickets"),
    "avg_resolution_hours": ("avg resolution time (hours)",
                             "ROUND(AVG(t.resolved_hours), 1)", "hours",
                             ["resolution time", "resolved hours",
                              "time to resolve", "how long to resolve"],
                             "support_tickets"),
    "avg_satisfaction": ("avg satisfaction score",
                         "ROUND(AVG(t.satisfaction_score), 2)", "score",
                         ["satisfaction", "satisfaction score"],
                         "support_tickets"),
    "avg_data_gb": ("avg data usage (GB)", "ROUND(AVG(u.data_gb), 1)", "gb",
                    ["average data usage", "data usage", "data gb", "gigabytes",
                     "average data", "avg data", "usage"],
                    "data_usage"),
    "avg_voice_minutes": ("avg voice minutes",
                          "ROUND(AVG(u.voice_minutes), 0)", "minutes",
                          ["voice minutes", "talk time", "minutes used"],
                          "data_usage"),
    "total_overage": ("total overage charges",
                      "ROUND(SUM(u.overage_charges), 2)", "usd",
                      ["overage", "overage charges"], "data_usage"),
}


def describe_schema():
    """Human/LLM-readable schema text."""
    lines = []
    for table, meta in TABLES.items():
        lines.append(f"TABLE {table} — {meta['description']}")
        for col, desc in meta["columns"].items():
            lines.append(f"  {col}: {desc}")
    return "\n".join(lines)
