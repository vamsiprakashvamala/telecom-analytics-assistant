---
metric_id: support_tickets
title: Support Tickets and Resolution
aliases: support ticket, tickets, support, resolution time, satisfaction, complaints, ticket category, resolved hours
sql_fragment: COUNT(*)
unit: tickets
---

# Support Tickets and Resolution

## Definition
Support interactions from `support_tickets`: one row per ticket with
category (billing, network, device, account, plan_change), priority
(low/medium/high/critical), resolution time in hours, and a 1–5
satisfaction score (NULL when the customer did not respond to the survey).

## Formula
- Ticket volume: `COUNT(*)` over tickets, optionally grouped by category
  or priority.
- Average resolution time: `ROUND(AVG(resolved_hours), 1)`.
- Average satisfaction: `ROUND(AVG(satisfaction_score), 2)` — AVG ignores
  NULLs, so the denominator is survey respondents only; state that.
- Tickets per customer joins tickets to customers on `customerID`.

## Grain
Ticket grain for volume/resolution; customer grain for per-customer rates
(join required).

## Filters
Churned-vs-retained ticket comparisons join `customers` and group by
`Churn`. `months_ago` 0 is the most recent month.

## Caveats
- This table is a synthetic extension generated for this demo (see
  data/schema_notes.md for the generation rules); ticket propensity was
  modeled to correlate with churn-risk factors, so ticket–churn
  associations demonstrate the method, not a measured real-world effect.
- Satisfaction averages exclude non-respondents; response bias is likely.
