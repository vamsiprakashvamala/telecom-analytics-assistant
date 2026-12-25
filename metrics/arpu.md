---
metric_id: arpu
title: ARPU and Monthly Revenue
aliases: arpu, average revenue per user, monthly revenue, total revenue, average monthly charge, monthly charges, revenue
sql_fragment: ROUND(AVG(MonthlyCharges), 2)
unit: usd
---

# ARPU and Monthly Revenue

## Definition
ARPU (average revenue per user) is the mean monthly charge across a customer
set. Monthly revenue is the sum of monthly charges. Both come from
`MonthlyCharges`, the customer's current monthly bill amount.

## Formula
- ARPU: `ROUND(AVG(MonthlyCharges), 2)`
- Monthly revenue: `ROUND(SUM(MonthlyCharges), 2)`
- Retained monthly revenue adds `WHERE Churn = 'No'`.

## Grain
One row per customer. Segment ARPU groups by contract, internet service, or
plan and averages within the group.

## Filters
Revenue questions about the current book exclude churned customers
(`Churn = 'No'`); revenue-at-risk questions use churned customers instead
(see revenue_at_risk.md).

## Caveats
- `MonthlyCharges` is the billed monthly amount, not cash collected; treat
  revenue figures as billed revenue.
- `TotalCharges` (lifetime billed) is blank for tenure-0 customers and is
  loaded as NULL — lifetime-revenue math must state how it treats them.
- ARPU comparisons across contract types partly reflect plan mix (fiber
  plans cost more), not pure price effects.
