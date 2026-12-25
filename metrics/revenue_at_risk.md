---
metric_id: revenue_at_risk
title: Revenue at Risk
aliases: revenue at risk, at-risk revenue, lost revenue, churned revenue, revenue lost
sql_fragment: ROUND(SUM(CASE WHEN Churn = 'Yes' THEN MonthlyCharges ELSE 0 END), 2)
unit: usd
---

# Revenue at Risk

## Definition
Monthly billed revenue attached to churned customers — the revenue the
business has already lost in this snapshot, and by extension the revenue a
segment puts at risk when its churn rate is applied to its base.

## Formula
`ROUND(SUM(CASE WHEN Churn = 'Yes' THEN MonthlyCharges ELSE 0 END), 2)`.
Per segment, group by the segment dimension and apply the same sum.

## Grain
Customer grain, aggregated to the requested segment (tenure bucket,
contract, internet service).

## Filters
Churned customers only. "Which tenure bucket contributes the most revenue
at risk" groups the churned-revenue sum by tenure bucket and ranks
descending.

## Caveats
- This is realized lost revenue in a snapshot, not a forecast. A forward
  "at risk" estimate would multiply a segment's retained revenue by its
  churn rate — a different number; the assistant labels which one it used.
- High-charge segments dominate this metric even at moderate churn rates;
  pair it with churn rate before drawing retention conclusions.
