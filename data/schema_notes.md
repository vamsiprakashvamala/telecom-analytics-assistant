# Schema notes — telecom.db

Built by `src/build_dataset.py` (seed 42, deterministic). `customers` is the published IBM Telco Customer Churn sample loaded by the Session 1 script; `usage_monthly` and `support_tickets` are synthetic extensions generated for this demo — they are NOT real customer records.

## `customers` — 7,043 rows

Columns: `customerID`, `gender`, `SeniorCitizen`, `Partner`, `Dependents`, `tenure`, `PhoneService`, `MultipleLines`, `InternetService`, `OnlineSecurity`, `OnlineBackup`, `DeviceProtection`, `TechSupport`, `StreamingTV`, `StreamingMovies`, `Contract`, `PaperlessBilling`, `PaymentMethod`, `MonthlyCharges`, `TotalCharges`, `Churn`, `plan_id`

## `plans` — 9 rows

Columns: `plan_id`, `plan_name`, `contract_type`, `internet_service`, `base_monthly_price`, `data_allowance_gb`

## `usage_monthly` — 68,638 rows

Columns: `customerID`, `months_ago`, `data_gb`, `voice_minutes`, `sms_count`, `overage_charges`

## `support_tickets` — 7,176 rows

Columns: `ticket_id`, `customerID`, `months_ago`, `category`, `priority`, `resolved_hours`, `satisfaction_score`

## Synthetic generation rules (usage_monthly)

- One row per customer per month for min(tenure, 12) months (tenure 0 → 1 partial month). `months_ago` 0 = most recent.
- Base data GB ~ Normal(mean, sd): Fiber (280, 90), DSL (110, 45), No internet (2.5, 2). Streaming TV/movies multiply mean by 1.25.
- Churned customers decay toward the churn month: factor 0.55 + 0.45 × (months_ago / 11).
- Voice minutes mean 420 with MultipleLines, else 260. SMS mean 55. Overage: DSL only, $0.10/GB above a 200 GB soft cap.

## Synthetic generation rules (support_tickets)

- Ticket propensity starts at 0.16 and rises with churn-risk factors: month-to-month +0.14, fiber +0.09, no tech support +0.09, electronic check +0.06, MonthlyCharges > $80 +0.06, tenure < 12 +0.06, churned +0.20 (capped 0.82; max 6 tickets).
- Categories: billing/network/device/account/plan_change; fiber shifts weight to network, electronic check to billing.
- Resolution hours by priority: critical 2–8, high 6–24, medium 12–72, low 24–168. Satisfaction 1–5 falls as resolution time rises and is lower for churned customers; 15% have no survey response (NULL).

## Cleaning choices inherited from Session 1

- TotalCharges: 11 blank values set to NULL (all are tenure=0 customers in this sample; kept, not dropped, so churn-rate denominators stay at the full row count).
- MonthlyCharges/TotalCharges cast to float; tenure/SeniorCitizen to int.
- `plan_id` added to customers via (Contract, InternetService); Session-1 ground-truth queries are unaffected.

Generated rows: usage_monthly 68,638, support_tickets 7,176.
