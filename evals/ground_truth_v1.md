# Ground truth v1 — first three eval answers (Session 1)

Computed directly in SQL against `customers`. These become the
expected answers for eval questions Q1, Q2, Q4 in `questions_v1.md`.

## Q1. What is the overall churn rate?

```sql
SELECT ROUND(100.0 * AVG(CASE WHEN Churn = 'Yes' THEN 1 ELSE 0 END), 2) AS churn_rate_pct, COUNT(*) AS customers FROM customers
```

| churn_rate_pct | customers |
| --- | --- |
| 26.54 | 7043 |

## Q2. Which contract type has the highest churn rate?

```sql
SELECT Contract, COUNT(*) AS customers, ROUND(100.0 * AVG(CASE WHEN Churn = 'Yes' THEN 1 ELSE 0 END), 2) AS churn_rate_pct FROM customers GROUP BY Contract ORDER BY churn_rate_pct DESC
```

| Contract | customers | churn_rate_pct |
| --- | --- | --- |
| Month-to-month | 3875 | 42.71 |
| One year | 1473 | 11.27 |
| Two year | 1695 | 2.83 |

## Q4. What is average monthly charge for churned vs retained customers?

```sql
SELECT Churn, COUNT(*) AS customers, ROUND(AVG(MonthlyCharges), 2) AS avg_monthly_charges FROM customers GROUP BY Churn ORDER BY Churn DESC
```

| Churn | customers | avg_monthly_charges |
| --- | --- | --- |
| Yes | 1869 | 74.44 |
| No | 5174 | 61.27 |
