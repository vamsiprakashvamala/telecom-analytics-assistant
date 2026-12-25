---
metric_id: tenure_cohorts
title: Tenure Cohorts
aliases: tenure bucket, tenure cohort, tenure, months with company, new customers, long-term customers
sql_fragment: CASE WHEN tenure <= 12 THEN '0-12' WHEN tenure <= 24 THEN '13-24' WHEN tenure <= 48 THEN '25-48' ELSE '49+' END
unit: months
---

# Tenure Cohorts

## Definition
Customers grouped by how long they have been with the company (`tenure`,
in months). Standard buckets for this analysis: 0–12, 13–24, 25–48, 49+
months.

## Formula
Bucket expression:
`CASE WHEN tenure <= 12 THEN '0-12' WHEN tenure <= 24 THEN '13-24'
WHEN tenure <= 48 THEN '25-48' ELSE '49+' END`.
Sort buckets in tenure order (0-12, 13-24, 25-48, 49+), not alphabetically.

## Grain
Customer grain; cohort metrics (churn rate, revenue at risk, customer
count) aggregate within each bucket.

## Filters
"Tenure under 12 months" means `tenure < 12` (strictly), which is not the
same set as the 0–12 bucket (`tenure <= 12`). The assistant keeps the two
distinct and states which it used.

## Caveats
- Early-tenure churn is structurally higher (trial/contract-free period);
  compare cohorts, not raw counts.
- Tenure 0 rows are new sign-ups with no billing history.
