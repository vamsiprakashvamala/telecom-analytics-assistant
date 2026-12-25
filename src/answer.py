"""Answer composition: turn an executed result set into a grounded answer.

Every number in the answer comes from the SQL result — never generated.
Each answer cites the metric doc that defined the metric and carries the
doc's key caveat where one applies (e.g. association-not-causation for
payment method and add-ons).
"""

from schema import DIMENSIONS, METRICS

# Caveats surfaced in answers, keyed by doc/metric context (from metrics/*.md).
CAVEATS = {
    "payment_method": "Payment method is an association, not a cause — electronic-check users skew month-to-month and price-sensitive.",
    "paperless_billing": "This is an association; paperless billing correlates with contract and payment-method mix.",
    "tech_support": "Add-on associations are confounded by contract type and engagement — treat as association, not proof of a retention effect.",
    "online_security": "Add-on associations are confounded by contract type and engagement — treat as association, not proof of a retention effect.",
    "online_backup": "Add-on associations are confounded by contract type and engagement — treat as association, not proof of a retention effect.",
    "device_protection": "Add-on associations are confounded by contract type and engagement — treat as association, not proof of a retention effect.",
    "streaming_tv": "Streaming raises monthly charges, mixing price and engagement effects.",
    "streaming_movies": "Streaming raises monthly charges, mixing price and engagement effects.",
    "support_tickets": "Ticket data is a synthetic extension modeled to correlate with churn risk — it demonstrates method, not a measured real-world effect.",
    "data_usage": "Usage data is a synthetic extension; churned customers were modeled with usage decaying toward the churn month.",
    "revenue_at_risk": "This is realized lost revenue in a snapshot, not a forecast.",
    "churn_rate": "Snapshot churn label from the sample base — not a monthly churn time series.",
}


def fmt(value, unit):
    if value is None:
        return "n/a"
    if unit == "percent":
        return f"{value:.2f}%"
    if unit == "usd":
        return f"${value:,.2f}"
    if unit in ("customers", "tickets"):
        return f"{int(round(value)):,}"
    if unit == "per_customer":
        return f"{value:.2f}"
    if unit == "gb":
        return f"{value:,.1f} GB"
    if unit == "hours":
        return f"{value:,.1f} hours"
    if unit == "minutes":
        return f"{value:,.0f} minutes"
    if unit == "months":
        return f"{value:,.1f} months"
    if unit == "score":
        return f"{value:.2f} / 5"
    return f"{value:,}"


def _dim_label(plan):
    if plan.dimension_key in DIMENSIONS:
        return DIMENSIONS[plan.dimension_key][0]
    return {"monthly_charge_quartile": "monthly-charge quartile",
            "service_combo": "service combination"}.get(plan.dimension_key, "")


def _row_dim_value(plan, columns, row):
    """Human label for a grouped row's dimension value(s)."""
    if plan.dimension_key == "segment":
        return f"{row[columns.index('contract')]} + {row[columns.index('internet_service')]}"
    if plan.dimension_key == "churn_status":
        return "Churned" if row[columns.index("churn")] == "Yes" else "Retained"
    if plan.dimension_key == "monthly_charge_quartile":
        return f"Q{row[columns.index('charge_quartile')]}"
    first = row[0]
    if plan.dimension_key in ("tech_support", "online_security", "online_backup",
                              "device_protection", "streaming_tv",
                              "streaming_movies", "multiple_lines",
                              "phone_service"):
        label = _dim_label(plan)
        return f"With {label}" if first == "Yes" else f"Without {label}"
    if plan.dimension_key == "paperless_billing":
        return "Paperless billing" if first == "Yes" else "Paper billing"
    if plan.dimension_key == "internet_service" and first == "No":
        return "No internet service"
    return str(first)


def _metric_value(plan, columns, row):
    return row[columns.index(plan.metric_key)]


def _customers_of(columns, row):
    return row[columns.index("customers")] if "customers" in columns else None


def compose(plan, columns, rows, doc):
    """Return (answer_text, caveat_text_or_None)."""
    metric_label, _, unit, _, _ = METRICS[plan.metric_key]
    caveat = None
    if plan.dimension_key in CAVEATS:
        caveat = CAVEATS[plan.dimension_key]
    elif plan.metric_key in ("ticket_count", "tickets_per_customer",
                             "avg_resolution_hours", "avg_satisfaction"):
        caveat = CAVEATS["support_tickets"]
    elif plan.metric_key in ("avg_data_gb", "avg_voice_minutes", "total_overage"):
        caveat = CAVEATS["data_usage"]
    elif plan.metric_key == "revenue_at_risk":
        caveat = CAVEATS["revenue_at_risk"]
    elif plan.metric_key == "churn_rate":
        caveat = CAVEATS["churn_rate"]

    if not rows:
        return "The query ran but returned no rows for that question.", caveat

    if plan.kind == "scalar":
        row = rows[0]
        value = _metric_value(plan, columns, row)
        customers = _customers_of(columns, row)
        scope = f" for {plan.filters_desc}" if plan.filters_desc else ""
        base_label = "distinct customers" if plan.extra.get("distinct") else "customers"
        if plan.metric_key == "churn_count":
            text = f"**{fmt(value, unit)}** customers churned{scope}"
        elif plan.metric_key == "customer_count":
            text = f"There are **{fmt(value, unit)}** customers{scope}"
        else:
            text = f"The {metric_label}{scope} is **{fmt(value, unit)}**"
            if plan.metric_key in ("avg_data_gb", "avg_voice_minutes"):
                text += " per customer-month"
        if plan.metric_key == "churn_rate" and customers:
            churned = round(value * customers / 100)
            text += f" ({churned:,} of {customers:,} customers)"
        elif customers and plan.metric_key != "customer_count":
            text += f" (base: {customers:,} {base_label})"
        return text + ".", caveat

    if plan.kind == "two_part":
        row = rows[0]
        customers = row[columns.index("customers")]
        churned = row[columns.index("churned_customers")]
        rate = row[columns.index("churn_rate")]
        scope = plan.filters_desc or "customers"
        return (f"**{churned:,}** {scope} churned, a churn rate of "
                f"**{fmt(rate, 'percent')}** ({churned:,} of {customers:,})."), caveat

    if plan.kind == "share":
        row = rows[0]
        pct = row[columns.index("share_pct")]
        matching = row[columns.index("matching_customers")]
        base = row[columns.index("base_customers")]
        return (f"**{fmt(pct, 'percent')}** of {plan.extra['base_desc']} "
                f"{plan.extra['condition_desc']} ({matching:,} of {base:,})."), caveat

    if plan.kind == "whatif":
        row = rows[0]
        base = row[columns.index("base_customers")]
        src = row[columns.index("source_rate_pct")]
        tgt = row[columns.index("target_rate_pct")]
        avoided = row[columns.index("avoided_churn")]
        return (f"If {plan.extra['source']} churn fell from **{fmt(src, 'percent')}** "
                f"to the {plan.extra['target']} rate of **{fmt(tgt, 'percent')}**, "
                f"about **{int(avoided):,} fewer customers** would churn "
                f"(of {base:,} {plan.extra['source']} customers)."), caveat

    if plan.kind == "quartile":
        parts = []
        for row in rows:
            q = row[columns.index("charge_quartile")]
            lo = row[columns.index("min_charge")]
            hi = row[columns.index("max_charge")]
            v = _metric_value(plan, columns, row)
            parts.append(f"Q{q} (${lo:,.2f}–${hi:,.2f}): **{fmt(v, unit)}**")
        return (f"{metric_label.capitalize()} by monthly-charge quartile — "
                + "; ".join(parts) + "."), caveat

    if plan.kind == "combo":
        top = rows[0]
        sec = top[columns.index("online_security")]
        tech = top[columns.index("tech_support")]
        tv = top[columns.index("streaming_tv")]
        churned = top[columns.index("churned_customers")]
        rate = top[columns.index("churn_rate")]
        customers = top[columns.index("customers")]
        return (f"The highest churn count is for internet customers with "
                f"OnlineSecurity={sec}, TechSupport={tech}, StreamingTV={tv}: "
                f"**{churned:,} churned** of {customers:,} customers "
                f"({fmt(rate, 'percent')} churn rate). Ranked by churned "
                f"count, not rate — the full top 5 is in the table."), caveat

    if plan.kind == "grouped":
        dim_label = _dim_label(plan)
        if plan.dimension_key == "months_ago":
            first, last = rows[0], rows[-1]
            return (f"Average data usage for {plan.filters_desc or 'customers'} "
                    f"moves from **{fmt(_metric_value(plan, columns, first), unit)}** "
                    f"12 months ago to **{fmt(_metric_value(plan, columns, last), unit)}** "
                    f"in the most recent month. Full monthly series in the table."), caveat
        if plan.dimension_key in ("churn_status", "tech_support",
                                  "paperless_billing", "online_security",
                                  "online_backup", "device_protection",
                                  "streaming_tv", "streaming_movies",
                                  "multiple_lines", "phone_service") and len(rows) == 2:
            a, b = rows[0], rows[1]
            va, vb = _metric_value(plan, columns, a), _metric_value(plan, columns, b)
            gap = abs(va - vb)
            gap_txt = f"{gap:.2f} points" if unit == "percent" else fmt(gap, unit)
            return (f"{_row_dim_value(plan, columns, a)}: **{fmt(va, unit)}** "
                    f"vs {_row_dim_value(plan, columns, b)}: **{fmt(vb, unit)}** "
                    f"— a gap of {gap_txt} in {metric_label}."), caveat
        if plan.ranking is None:
            # Breakdown phrasing: list every group in returned order, then
            # name the max explicitly (returned order may be natural, e.g.
            # tenure buckets, not metric order).
            listing = "; ".join(
                f"{_row_dim_value(plan, columns, r)} **{fmt(_metric_value(plan, columns, r), unit)}**"
                for r in rows[:8])
            best = max(rows, key=lambda r: _metric_value(plan, columns, r))
            label = metric_label[0].upper() + metric_label[1:]
            return (f"{label} by {dim_label}: {listing}. "
                    f"Highest: {_row_dim_value(plan, columns, best)}."), caveat
        ranked = plan.ranking
        top = rows[0]
        top_name = _row_dim_value(plan, columns, top)
        top_val = _metric_value(plan, columns, top)
        top_customers = _customers_of(columns, top)
        superlative = "highest" if ranked == "desc" else "lowest"
        text = (f"**{top_name}** has the {superlative} {metric_label} at "
                f"**{fmt(top_val, unit)}**")
        if top_customers:
            text += f" (base: {top_customers:,} customers)"
        if len(rows) > 1:
            others = "; ".join(
                f"{_row_dim_value(plan, columns, r)} {fmt(_metric_value(plan, columns, r), unit)}"
                for r in rows[1:4])
            text += f". Others: {others}"
            if len(rows) > 4:
                text += f" (+{len(rows) - 4} more in the table)"
        return text + ".", caveat

    return "Result computed — see the table.", caveat


def compose_doc_answer(doc):
    """Answer a definition question from the retrieved doc body."""
    body = doc["body"]
    # Take the Definition + Formula sections.
    parts = []
    for section in ("## Definition", "## Formula"):
        idx = body.find(section)
        if idx != -1:
            rest = body[idx + len(section):]
            nxt = rest.find("\n## ")
            parts.append((rest[:nxt] if nxt != -1 else rest).strip())
    text = "\n\n".join(parts) if parts else body[:600]
    return text
