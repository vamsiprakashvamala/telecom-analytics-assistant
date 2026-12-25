# Metric definitions (RAG corpus)

One doc per metric — this corpus is the RAG differentiator: the assistant
retrieves the governing doc, generates SQL from its formula, and cites it
in the answer. Each doc has machine-readable front-matter (`metric_id`,
`aliases`, `sql_fragment`, `unit`) plus human-readable definition,
formula, grain, filters, and caveats.

| Doc | Covers |
| --- | --- |
| `churn_rate.md` | churn rate / churn count |
| `arpu.md` | ARPU, monthly revenue |
| `revenue_at_risk.md` | churned-customer revenue |
| `tenure_cohorts.md` | tenure buckets 0–12 / 13–24 / 25–48 / 49+ |
| `contract_mix.md` | contract types, segments, what-if framing |
| `payment_method_mix.md` | payment methods, paperless billing |
| `monthly_charges.md` | monthly charges, charge quartiles |
| `support_tickets.md` | ticket volume, resolution, satisfaction (synthetic table) |
| `data_usage.md` | data/voice usage, overage (synthetic table) |
| `retention_levers.md` | service add-ons, bundle definitions |

Seed caveat from Session 1 data: `TotalCharges` is blank for tenure-0
customers (loaded as NULL, rows kept) — any total-charges metric must
state how it treats them.
