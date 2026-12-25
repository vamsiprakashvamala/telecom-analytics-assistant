---
metric_id: retention_levers
title: Retention Levers and Service Add-ons
aliases: tech support, online security, online backup, device protection, streaming, retention, add-ons, services, multiple lines, phone service
sql_fragment: ROUND(100.0 * AVG(CASE WHEN Churn = 'Yes' THEN 1 ELSE 0 END), 2)
unit: percent
---

# Retention Levers and Service Add-ons

## Definition
Service add-ons recorded per customer: PhoneService, MultipleLines,
OnlineSecurity, OnlineBackup, DeviceProtection, TechSupport, StreamingTV,
StreamingMovies. Retention analysis compares churn between customers with
and without each add-on. "No internet service" is a distinct value for
internet-dependent add-ons and must not be merged with "No".

## Formula
For each add-on, churn rate grouped by the add-on column, restricted to
customers who could have the add-on (internet add-ons: `InternetService
!= 'No'`; MultipleLines: `PhoneService = 'Yes'`).

## Grain
Customer grain aggregated to add-on Yes/No.

## Filters
Service-combination questions ("which combination of services has the
highest churn count") group by the add-on bundle and rank by churned
customer count, not rate — counts and rates answer different questions and
the assistant states which it ranked by.

## Caveats
- Add-on associations are confounded: customers who buy tech support and
  security skew toward term contracts and higher engagement. Report as
  association; a causal retention claim needs an experiment.
- Streaming add-ons raise monthly charges, mixing price and engagement
  effects in opposite directions.
