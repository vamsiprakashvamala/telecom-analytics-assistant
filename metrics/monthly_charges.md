---
metric_id: monthly_charges
title: Monthly Charges and Charge Quartiles
aliases: monthly charges, monthly charge, charge quartile, price quartile, expensive, cheapest, bill amount
sql_fragment: ROUND(AVG(MonthlyCharges), 2)
unit: usd
---

# Monthly Charges and Charge Quartiles

## Definition
`MonthlyCharges` is the customer's current monthly bill in USD. Charge
quartiles split customers into four equal-count bands by monthly charge
(Q1 cheapest → Q4 most expensive) using NTILE(4) over MonthlyCharges.

## Formula
- Average monthly charge: `ROUND(AVG(MonthlyCharges), 2)`
- Quartile assignment: `NTILE(4) OVER (ORDER BY MonthlyCharges)`, then the
  churn-rate formula per quartile.

## Grain
Customer grain. Quartile questions first assign each customer a quartile,
then aggregate churn within it.

## Filters
Churned-vs-retained comparisons group by `Churn`. Quartile boundaries are
data-driven (equal customer counts), so the assistant reports the charge
range of each quartile alongside its churn rate.

## Caveats
- Higher charges correlate with fiber service and add-on bundles; charge
  effects are not pure price effects.
- `TotalCharges` is lifetime billed and is NULL for tenure-0 customers;
  it is not used for monthly-charge metrics.
