---
metric_id: data_usage
title: Data Usage and Overage
aliases: data usage, data gb, gigabytes, usage, voice minutes, sms, overage, network usage, consumption
sql_fragment: ROUND(AVG(data_gb), 1)
unit: gb
---

# Data Usage and Overage

## Definition
Monthly consumption from `usage_monthly`: data gigabytes, voice minutes,
SMS count, and overage charges. One row per customer per month;
`months_ago` 0 is the most recent month, up to 11 months back.

## Formula
- Average data usage: `ROUND(AVG(data_gb), 1)` over usage rows.
- Usage by segment joins `customers` (contract, internet service, churn)
  or `plans` (plan name, data allowance).
- Overage applies to DSL customers above a 200 GB soft cap at $0.10/GB;
  fiber plans are unlimited (plan allowance in `plans` is 500 GB for DSL,
  NULL/unlimited for fiber).

## Grain
Customer-month grain. Per-customer averages first average within customer,
then across customers, when the question asks about customers rather than
customer-months.

## Filters
Recent-usage questions filter `months_ago = 0`. Trend questions group by
`months_ago` (remember: higher months_ago = older).

## Caveats
- Synthetic extension (see data/schema_notes.md): churned customers were
  modeled with usage decaying toward the churn month, so usage–churn
  patterns demonstrate method, not measured behavior.
- Customers contribute different numbers of months (min(tenure, 12));
  long-tenure customers weight row-level averages more heavily.
