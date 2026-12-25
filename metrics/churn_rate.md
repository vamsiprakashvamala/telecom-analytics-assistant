---
metric_id: churn_rate
title: Churn Rate
aliases: churn rate, churn percentage, attrition rate, churned share, percent churned, churn
sql_fragment: ROUND(100.0 * AVG(CASE WHEN Churn = 'Yes' THEN 1 ELSE 0 END), 2)
unit: percent
---

# Churn Rate

## Definition
The percentage of customers in the base who have churned (cancelled service)
in the observation window. In this dataset `Churn = 'Yes'` marks a churned
customer; everyone else is retained.

## Formula
`100 × churned customers / total customers`, computed in SQL as
`ROUND(100.0 * AVG(CASE WHEN Churn = 'Yes' THEN 1 ELSE 0 END), 2)`.

## Grain
One row per customer in `customers`. Segment churn rates group by a
dimension (contract, internet service, payment method, tenure bucket) and
apply the same formula inside each group.

## Filters
None by default — the denominator is the full loaded base (7,043 customers).
Segment questions add a `GROUP BY`; filtered questions ("churn rate for
fiber customers") restrict both numerator and denominator.

## Caveats
- This is a snapshot churn label, not a monthly churn time series — do not
  annualize it.
- Always report the customer count next to a segment churn rate: small
  segments produce volatile percentages. Segment rankings use a minimum
  base of 100 customers unless asked otherwise.
- Tenure-0 customers (11 rows, blank TotalCharges in the source) stay in the
  denominator.
