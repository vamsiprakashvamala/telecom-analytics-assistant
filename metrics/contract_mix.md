---
metric_id: contract_mix
title: Contract Mix and Segments
aliases: contract type, contract mix, month-to-month, one year, two year, segment, segments, contract and internet, plan, plans, plan name
sql_fragment: Contract
unit: category
---

# Contract Mix and Segments

## Definition
`Contract` is the customer's commitment type: Month-to-month, One year, or
Two year. A customer segment in this analysis is the combination of
contract type and internet service (Contract × InternetService) — nine
segments that map one-to-one onto the `plans` catalog.

## Formula
Segment churn rate applies the churn-rate formula (see churn_rate.md)
grouped by `Contract, InternetService`. Segment rankings require a minimum
of 100 customers per segment unless the question says otherwise.

## Grain
Customer grain aggregated to contract, or to contract × internet segments.

## Filters
"What-if" questions (e.g., month-to-month churn dropping to the one-year
rate) are answered arithmetically from the two segment rates and the
month-to-month base: avoided churn = base × (current rate − target rate).

## Caveats
- Contract type is the single strongest churn separator in this data;
  month-to-month customers churn at many times the two-year rate.
- Segment effects confound price: fiber segments carry higher monthly
  charges, so segment churn mixes commitment and price sensitivity.
