# Eval questions v1 (20 starter questions)

Expected answers come from SQL run against `customers` — Session 1 computed
Q1, Q2, Q4 in `ground_truth_v1.md`; the rest get expected SQL in the eval
harness session. Score: execution accuracy (SQL runs and returns the right
result set) and answer accuracy (final number matches ground truth).

1. What is the overall churn rate? ✅ ground truth computed (Session 1)
2. Which contract type has the highest churn rate? ✅ ground truth computed (Session 1)
3. How does churn vary by tenure bucket (0–12, 13–24, 25–48, 49+ months)?
4. What is average monthly charge for churned vs retained customers? ✅ ground truth computed (Session 1)
5. Which payment method is associated with the highest churn?
6. How many customers churned with month-to-month contracts and fiber internet?
7. What is total monthly revenue from retained customers?
8. Which internet service type has the lowest churn?
9. How does churn differ for customers with tech support vs without?
10. What share of churned customers had tenure under 12 months?
11. Which combination of services has the highest churn count?
12. What is ARPU by contract type?
13. How many senior citizens churned, and what is their churn rate?
14. Does paperless billing correlate with higher churn?
15. What is the churn rate for customers with multiple lines?
16. Which tenure bucket contributes the most revenue at risk?
17. How does churn vary by monthly-charge quartile?
18. What percentage of fiber customers also have streaming TV?
19. List the top 5 customer segments (contract × internet) by churn rate, minimum 100 customers.
20. If month-to-month churn dropped to the one-year-contract rate, how many fewer customers would churn?
