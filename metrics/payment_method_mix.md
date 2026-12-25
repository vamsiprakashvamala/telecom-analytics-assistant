---
metric_id: payment_method_mix
title: Payment Method Mix and Paperless Billing
aliases: payment method, electronic check, mailed check, bank transfer, credit card, paperless billing, billing method
sql_fragment: PaymentMethod
unit: category
---

# Payment Method Mix and Paperless Billing

## Definition
`PaymentMethod` records how the customer pays: Electronic check, Mailed
check, Bank transfer (automatic), or Credit card (automatic).
`PaperlessBilling` (Yes/No) records whether bills are delivered digitally.

## Formula
Churn-by-payment applies the churn-rate formula grouped by `PaymentMethod`;
paperless-billing correlation compares churn rate for `PaperlessBilling`
Yes vs No.

## Grain
Customer grain aggregated to payment method or billing type.

## Filters
None by default. Association questions ("does paperless billing correlate
with higher churn") compare the two group rates and report the gap in
percentage points.

## Caveats
- Payment method is an association, not a cause: electronic-check users
  skew month-to-month and price-sensitive, which drives much of the gap.
  The assistant reports association language ("associated with"), never
  causation, for this metric.
- Automatic payment methods (bank transfer, credit card) carry lower
  churn partly because they correlate with term contracts.
