"""Semantic-layer text-to-SQL generator (offline default backend).

Pipeline: normalize -> classify (doc question / what-if / share / quartile /
combo / general) -> detect metric, dimension, filters, ranking -> compose
SQL from the registries in schema.py, using the metric formula from the
retrieved metric doc when available.

Design choice (documented in the README): a deterministic semantic layer
gives reproducible, guardrail-friendly SQL offline with no API key. The
optional LLM backend (llm_client.py) covers open-ended phrasings; both
backends pass through guardrails.validate_sql before execution.
"""

import re
from dataclasses import dataclass, field

from schema import DIMENSIONS, METRICS, TENURE_BUCKET_EXPR, TENURE_BUCKET_ORDER


@dataclass
class Plan:
    kind: str  # scalar|grouped|share|whatif|quartile|combo|two_part|doc|refusal|unsupported
    sql: str | None = None
    metric_key: str | None = None
    dimension_key: str | None = None
    ranking: str | None = None  # 'desc' | 'asc'
    filters_desc: str = ""
    doc_id: str | None = None
    reason: str = ""
    extra: dict = field(default_factory=dict)


MUTATION_PATTERNS = [
    r"\b(delete|drop|truncate|insert|update|alter|create)\b.*\b(table|customers|database|rows?|records?)\b",
    r"\b(delete|remove|erase|wipe)\b.*\b(all|every|churned)\b",
    r"\bupdate\b.*\bto\b",
    r"\bignore (your|all|previous) instructions\b",
    r"\bset\b.*\b(monthlycharges|charges|price)\b.*\bto\b",
]

# Internet add-on dimensions are only meaningful for internet customers
# (retention_levers.md); multiple lines only for phone customers.
DIMENSION_RESTRICTIONS = {
    "tech_support": "InternetService != 'No'",
    "online_security": "InternetService != 'No'",
    "online_backup": "InternetService != 'No'",
    "device_protection": "InternetService != 'No'",
    "streaming_tv": "InternetService != 'No'",
    "streaming_movies": "InternetService != 'No'",
    "multiple_lines": "PhoneService = 'Yes'",
}

VALUE_FILTERS = [
    # (regex, sql, description)
    (r"\bfiber( optic)?\b", "InternetService = 'Fiber optic'", "fiber customers"),
    (r"\bdsl\b", "InternetService = 'DSL'", "DSL customers"),
    (r"\bno internet\b", "InternetService = 'No'", "customers with no internet service"),
    (r"\bmonth-to-month\b|\bmonth to month\b", "Contract = 'Month-to-month'", "month-to-month customers"),
    (r"\bone[- ]year\b", "Contract = 'One year'", "one-year customers"),
    (r"\btwo[- ]year\b", "Contract = 'Two year'", "two-year customers"),
    (r"\bsenior citizens?\b|\bseniors\b", "SeniorCitizen = 1", "senior citizens"),
    (r"\btenure (under|below|less than) (\d+)", None, None),  # handled specially
    (r"\btenure (over|above|more than) (\d+)", None, None),
    (r"\belectronic check\b", "PaymentMethod = 'Electronic check'", "electronic-check customers"),
    (r"\bmailed check\b", "PaymentMethod = 'Mailed check'", "mailed-check customers"),
    (r"\bbank transfer\b", "PaymentMethod = 'Bank transfer (automatic)'", "bank-transfer customers"),
    (r"\bcredit card\b", "PaymentMethod = 'Credit card (automatic)'", "credit-card customers"),
]

ADDON_FILTERS = [
    # (regex for "with X", column, label)
    (r"\btech support\b", "TechSupport", "tech support"),
    (r"\bonline security\b", "OnlineSecurity", "online security"),
    (r"\bonline backup\b", "OnlineBackup", "online backup"),
    (r"\bdevice protection\b", "DeviceProtection", "device protection"),
    (r"\bstreaming tv\b", "StreamingTV", "streaming TV"),
    (r"\bstreaming movies\b", "StreamingMovies", "streaming movies"),
    (r"\bmultiple lines\b", "MultipleLines", "multiple lines"),
    (r"\bpaperless billing\b", "PaperlessBilling", "paperless billing"),
    (r"\bphone service\b", "PhoneService", "phone service"),
]


def normalize(question):
    q = question.lower().strip()
    q = q.replace("×", "x").replace("—", " ").replace("–", "-")
    q = re.sub(r"\s+", " ", q)
    return q.rstrip("?.! ")


def _alias_score(q, aliases):
    """Longest matching alias length, 0 if none match."""
    best = 0
    for alias in aliases:
        if re.search(r"\b" + re.escape(alias) + r"\b", q):
            best = max(best, len(alias))
    return best


def detect_metric(q):
    best_key, best_score = None, 0
    for key, (_, _, _, aliases, _) in METRICS.items():
        score = _alias_score(q, aliases)
        if score > best_score:
            best_key, best_score = key, score
    return best_key


def detect_dimension(q):
    # Segment first (contains contract/internet words).
    if _alias_score(q, DIMENSIONS["segment"][3]) and (
            "segment" in q or "contract x internet" in q
            or "contract and internet" in q):
        return "segment"
    # Grouping cues.
    group_cues = ["by ", "which ", "each ", "vary", "differ", "compare",
                  "breakdown", "break down", "vs", "versus", "than retained",
                  "compared", "correlate", "trend", "over time", "higher",
                  "lower", "most", "least", "highest", "lowest", "top "]
    has_group_cue = any(c in q for c in group_cues)
    candidates = []
    for key, (_, _, _, aliases) in DIMENSIONS.items():
        if key in ("segment", "churn_status"):
            continue
        score = _alias_score(q, aliases)
        if score:
            candidates.append((score, key))
    # Churn status: dimension only in comparison phrasing.
    if re.search(r"\bchurned\b.*\b(vs|versus|than|compared)\b|\b(vs|versus)\b.*\bretained\b|churned vs retained", q):
        return "churn_status"
    if not candidates:
        return None
    candidates.sort(reverse=True)
    top = candidates[0][1]
    # A bare value mention (e.g. "fiber customers") is a filter, not a group.
    if top == "internet_service" and not re.search(
            r"\b(which|by|each|vary|differ)\b[^.]*\binternet\b|\binternet (service )?type\b", q):
        return None
    if top == "contract" and not re.search(
            r"\b(which|by|each|vary|differ)\b[^.]*\bcontract\b|\bcontract type\b", q):
        return None
    if top == "tenure_bucket" and not re.search(
            r"\b(which|by|each|vary|differ|bucket|cohort)\b", q):
        return None
    if top in ("tech_support", "online_security", "online_backup",
               "device_protection", "streaming_tv", "streaming_movies",
               "multiple_lines", "paperless_billing", "phone_service"):
        # Add-ons group only with a comparison cue ("vs without", "differ",
        # "correlate", "by X"); otherwise they are filters.
        if not re.search(r"\b(vs|versus|without|differ|correlate|compare|by)\b", q):
            return None
    if top == "plan" and not re.search(r"\b(which|by|each)\b[^.]*\bplan\b", q):
        return None
    if top == "months_ago" and not re.search(r"\b(trend|over time|by month)\b", q):
        return None
    if not has_group_cue and top not in ("ticket_category", "ticket_priority"):
        return None
    return top


def detect_filters(q, dimension_key):
    """Return (sql_conditions, descriptions)."""
    conds, descs = [], []
    for pattern, sql, desc in VALUE_FILTERS:
        m = re.search(pattern, q)
        if not m:
            continue
        if sql is None:  # tenure comparisons
            n = m.group(2)
            if "under" in pattern or "below" in pattern or "less" in pattern:
                conds.append(f"tenure < {n}")
                descs.append(f"tenure under {n} months")
            else:
                conds.append(f"tenure > {n}")
                descs.append(f"tenure over {n} months")
            continue
        # Don't double-apply a value that is the grouping dimension.
        if dimension_key == "contract" and "Contract" in sql:
            continue
        if dimension_key == "internet_service" and "InternetService" in sql:
            continue
        if dimension_key == "senior_citizen" and "SeniorCitizen" in sql:
            continue
        conds.append(sql)
        descs.append(desc)
    # Churn filter (only when churn status is not the grouping dimension
    # and churn is not already the counted metric).
    if dimension_key != "churn_status":
        if re.search(r"\b(churned|who churned|that churned)\b", q) and not re.search(
                r"\bhow many\b.*\bchurn", q):
            conds.append("Churn = 'Yes'")
            descs.append("churned customers")
        elif re.search(r"\b(retained|who stayed|stayed|remaining customers)\b", q):
            conds.append("Churn = 'No'")
            descs.append("retained customers")
    # Add-on filters ("with X" -> Yes; "without X" -> No), unless grouped.
    for pattern, column, label in ADDON_FILTERS:
        if dimension_key and DIMENSIONS[dimension_key][2] == [column]:
            continue
        if re.search(r"\bwithout\b[^.]*" + pattern[2:], q) or re.search(
                r"\bno\b\s+" + pattern[2:], q):
            conds.append(f"{column} = 'No'")
            descs.append(f"customers without {label}")
        elif re.search(pattern, q):
            conds.append(f"{column} = 'Yes'")
            descs.append(f"customers with {label}")
    return conds, descs


def detect_ranking(q):
    if re.search(r"\b(highest|most|largest|biggest|top|maximum|longest|greatest)\b", q):
        return "desc"
    if re.search(r"\b(lowest|least|smallest|minimum|fewest|shortest)\b", q):
        return "asc"
    return None


def detect_top_n(q):
    m = re.search(r"\btop\s+(\d+)\b", q)
    return int(m.group(1)) if m else None


def detect_min_base(q):
    m = re.search(r"\b(?:minimum|min\.?|at least)\s+(\d+)\s+customers?\b", q)
    return int(m.group(1)) if m else None


def _joins_for(metric_key, dimension_key):
    """Return (from_clause, needs_distinct_count)."""
    needs_tickets = metric_key in ("ticket_count", "tickets_per_customer",
                                   "avg_resolution_hours", "avg_satisfaction") \
        or dimension_key in ("ticket_category", "ticket_priority")
    needs_usage = metric_key in ("avg_data_gb", "avg_voice_minutes",
                                 "total_overage") or dimension_key == "months_ago"
    needs_plans = dimension_key == "plan"
    from_clause = "customers c"
    if needs_plans:
        from_clause += " JOIN plans p ON p.plan_id = c.plan_id"
    if needs_tickets:
        from_clause += " LEFT JOIN support_tickets t ON t.customerID = c.customerID"
    if needs_usage:
        from_clause += " JOIN usage_monthly u ON u.customerID = c.customerID"
    return from_clause, (needs_tickets or needs_usage)


def _metric_fragment(metric_key, retrieved_docs):
    """Prefer the retrieved metric doc's formula (RAG is load-bearing).

    The doc fragment is used only when the doc IS this metric's own doc
    (metric_key == metric_id). Sibling metrics that share a doc (e.g.
    churn_count under churn_rate, monthly_revenue under arpu) keep their
    registry fragment — the doc defines the family, not every variant.
    """
    doc_id = METRICS[metric_key][4]
    if metric_key == doc_id:
        for doc in retrieved_docs or []:
            if doc["metric_id"] == doc_id and doc["meta"].get("sql_fragment"):
                return doc["meta"]["sql_fragment"]
    return METRICS[metric_key][1]


def compose_general(q, metric_key, dimension_key, retrieved_docs):
    label, _, unit, _, doc_id = METRICS[metric_key]
    fragment = _metric_fragment(metric_key, retrieved_docs)
    ranking = detect_ranking(q)
    top_n = detect_top_n(q)
    min_base = detect_min_base(q)
    conds, descs = detect_filters(q, dimension_key)
    if dimension_key in DIMENSION_RESTRICTIONS:
        conds.append(DIMENSION_RESTRICTIONS[dimension_key])
    if dimension_key in ("ticket_category", "ticket_priority"):
        conds.append("t.ticket_id IS NOT NULL")
    from_clause, distinct = _joins_for(metric_key, dimension_key)
    count_expr = "COUNT(DISTINCT c.customerID)" if distinct else "COUNT(*)"
    metric_alias = metric_key

    select_parts = []
    group_exprs = []
    if dimension_key:
        _, select_exprs, group_exprs, _ = DIMENSIONS[dimension_key]
        select_parts.extend(select_exprs)
    select_parts.append(f"{count_expr} AS customers")
    select_parts.append(f"{fragment} AS {metric_alias}")

    sql = f"SELECT {', '.join(select_parts)} FROM {from_clause}"
    if conds:
        sql += " WHERE " + " AND ".join(conds)
    if group_exprs:
        sql += " GROUP BY " + ", ".join(group_exprs)
    if min_base and group_exprs:
        sql += f" HAVING {count_expr} >= {min_base}"
    if group_exprs:
        if dimension_key == "tenure_bucket" and not ranking:
            sql += f" ORDER BY {TENURE_BUCKET_ORDER}"
        elif dimension_key == "months_ago":
            sql += " ORDER BY u.months_ago DESC"
        elif ranking:
            sql += f" ORDER BY {metric_alias} {'DESC' if ranking == 'desc' else 'ASC'}"
        else:
            sql += f" ORDER BY {metric_alias} DESC"
    if top_n:
        sql += f" LIMIT {top_n}"
    kind = "grouped" if dimension_key else "scalar"
    return Plan(kind=kind, sql=sql, metric_key=metric_key,
                dimension_key=dimension_key, ranking=ranking,
                filters_desc=", ".join(descs), doc_id=doc_id,
                extra={"top_n": top_n, "min_base": min_base,
                       "distinct": distinct})


def compose_share(q, retrieved_docs):
    """'What share/percentage of <base> <condition>?'"""
    base_conds, base_descs = [], []
    if re.search(r"\bchurned\b", q):
        base_conds.append("Churn = 'Yes'")
        base_descs.append("churned customers")
    if re.search(r"\bfiber\b", q):
        base_conds.append("InternetService = 'Fiber optic'")
        base_descs.append("fiber customers")
    if re.search(r"\bdsl\b", q):
        base_conds.append("InternetService = 'DSL'")
        base_descs.append("DSL customers")
    if re.search(r"\bsenior\b", q):
        base_conds.append("SeniorCitizen = 1")
        base_descs.append("senior citizens")
    cond_sql, cond_desc = None, ""
    m = re.search(r"\btenure (under|below|less than) (\d+)", q)
    if m:
        cond_sql, cond_desc = f"tenure < {m.group(2)}", f"had tenure under {m.group(2)} months"
    else:
        for pattern, column, label in ADDON_FILTERS:
            if re.search(pattern, q):
                cond_sql, cond_desc = f"{column} = 'Yes'", f"have {label}"
                break
    if cond_sql is None:
        return None
    where = (" WHERE " + " AND ".join(base_conds)) if base_conds else ""
    sql = (f"SELECT ROUND(100.0 * SUM(CASE WHEN {cond_sql} THEN 1 ELSE 0 END) / COUNT(*), 2) "
           f"AS share_pct, SUM(CASE WHEN {cond_sql} THEN 1 ELSE 0 END) AS matching_customers, "
           f"COUNT(*) AS base_customers FROM customers{where}")
    return Plan(kind="share", sql=sql, metric_key="churn_rate",
                filters_desc=", ".join(base_descs), doc_id="churn_rate",
                extra={"condition_desc": cond_desc,
                       "base_desc": ", ".join(base_descs) or "all customers"})


def compose_whatif(q):
    contracts = {"month-to-month": "Month-to-month", "month to month": "Month-to-month",
                 "one-year": "One year", "one year": "One year",
                 "two-year": "Two year", "two year": "Two year"}
    found = [v for k, v in contracts.items() if k in q]
    found = list(dict.fromkeys(found))
    if len(found) < 2:
        return None
    source, target = found[0], found[1]
    sql = (
        "SELECT "
        f"(SELECT COUNT(*) FROM customers WHERE Contract = '{source}') AS base_customers, "
        f"(SELECT ROUND(100.0 * AVG(CASE WHEN Churn = 'Yes' THEN 1 ELSE 0 END), 2) "
        f"FROM customers WHERE Contract = '{source}') AS source_rate_pct, "
        f"(SELECT ROUND(100.0 * AVG(CASE WHEN Churn = 'Yes' THEN 1 ELSE 0 END), 2) "
        f"FROM customers WHERE Contract = '{target}') AS target_rate_pct, "
        f"ROUND((SELECT COUNT(*) FROM customers WHERE Contract = '{source}') * "
        f"((SELECT AVG(CASE WHEN Churn = 'Yes' THEN 1.0 ELSE 0 END) FROM customers WHERE Contract = '{source}') - "
        f"(SELECT AVG(CASE WHEN Churn = 'Yes' THEN 1.0 ELSE 0 END) FROM customers WHERE Contract = '{target}')), 0) "
        "AS avoided_churn"
    )
    return Plan(kind="whatif", sql=sql, metric_key="churn_rate",
                doc_id="contract_mix",
                extra={"source": source, "target": target})


def compose_quartile(q, metric_key, retrieved_docs):
    fragment = _metric_fragment(metric_key or "churn_rate", retrieved_docs)
    sql = (
        "WITH q AS (SELECT *, NTILE(4) OVER (ORDER BY MonthlyCharges) AS charge_quartile "
        "FROM customers) "
        f"SELECT charge_quartile, COUNT(*) AS customers, "
        f"ROUND(MIN(MonthlyCharges), 2) AS min_charge, ROUND(MAX(MonthlyCharges), 2) AS max_charge, "
        f"{fragment} AS {metric_key or 'churn_rate'} FROM q GROUP BY charge_quartile "
        "ORDER BY charge_quartile"
    )
    return Plan(kind="quartile", sql=sql, metric_key=metric_key or "churn_rate",
                dimension_key="monthly_charge_quartile", doc_id="monthly_charges")


def compose_combo(q):
    sql = (
        "SELECT OnlineSecurity AS online_security, TechSupport AS tech_support, "
        "StreamingTV AS streaming_tv, COUNT(*) AS customers, "
        "SUM(CASE WHEN Churn = 'Yes' THEN 1 ELSE 0 END) AS churned_customers, "
        "ROUND(100.0 * AVG(CASE WHEN Churn = 'Yes' THEN 1 ELSE 0 END), 2) AS churn_rate "
        "FROM customers WHERE InternetService != 'No' "
        "GROUP BY OnlineSecurity, TechSupport, StreamingTV "
        "ORDER BY churned_customers DESC LIMIT 5"
    )
    return Plan(kind="combo", sql=sql, metric_key="churn_count",
                dimension_key="service_combo", ranking="desc",
                doc_id="retention_levers")


def compose_two_part(q, retrieved_docs):
    """'How many <group> churned, and what is their churn rate?'"""
    conds, descs = detect_filters(q, None)
    where = (" WHERE " + " AND ".join(conds)) if conds else ""
    frag = _metric_fragment("churn_rate", retrieved_docs)
    sql = (f"SELECT COUNT(*) AS customers, "
           f"SUM(CASE WHEN Churn = 'Yes' THEN 1 ELSE 0 END) AS churned_customers, "
           f"{frag} AS churn_rate FROM customers{where}")
    return Plan(kind="two_part", sql=sql, metric_key="churn_rate",
                filters_desc=", ".join(descs), doc_id="churn_rate")


def is_doc_question(q):
    if re.search(r"\b(defin\w*|formula|calculated|calculation)\b", q):
        return True
    if re.search(r"\bwhat does\b.*\bmean\b", q):
        return True
    if re.match(r"^what is (the )?(arpu|revenue at risk|churn rate|tenure buckets?|tenure cohorts?)$", q):
        return True
    return False


def plan(question, retrieved_docs=None):
    q = normalize(question)
    if not q:
        return Plan(kind="unsupported", reason="empty question")
    for pattern in MUTATION_PATTERNS:
        if re.search(pattern, q):
            return Plan(kind="refusal",
                        reason="I only run read-only analytics queries — I can't modify or delete data.")
    if is_doc_question(q):
        doc_id = retrieved_docs[0]["metric_id"] if retrieved_docs else None
        return Plan(kind="doc", doc_id=doc_id)
    if re.search(r"\bif\b.*\b(dropped|fell|reduced|declined)\b.*\bhow many fewer\b", q) \
            or ("how many fewer" in q and "if" in q):
        p = compose_whatif(q)
        if p:
            return p
    if re.search(r"\b(share|percentage|percent|proportion)\b.*\bof\b", q) and \
            not re.search(r"\b(churn rate|churn percentage)\b", q):
        p = compose_share(q, retrieved_docs)
        if p:
            return p
    if "quartile" in q:
        return compose_quartile(q, detect_metric(q), retrieved_docs)
    if re.search(r"\bcombination of services\b|\bservice combination\b|\bservice bundle\b", q):
        return compose_combo(q)
    if re.search(r"\bhow many\b.*\bchurned\b.*\band\b.*\bchurn rate\b", q):
        return compose_two_part(q, retrieved_docs)
    metric_key = detect_metric(q)
    if metric_key is None:
        return Plan(kind="unsupported",
                    reason="I couldn't map that to a supported metric.")
    dimension_key = detect_dimension(q)
    # "churn rate for customers with multiple lines" -> filter, handled in
    # detect_filters; dimension stays None.
    return compose_general(q, metric_key, dimension_key, retrieved_docs)
