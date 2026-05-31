---
title: "IL analytics only consumes effective_forward_rpi_pct; index_ratio is informational"
tags: [il-gilts, gilt-analytics, observed-inflation, ons-chaw]
date: 2026-05-31
---

## Problem

A reasonable assumption when adding a second observed-inflation source (ONS CHAW) is
that `index_ratio` and `reference_rpi` from the resolved contract feed into the real
GRY computation, and therefore must be computed precisely for any alternative source
to be a valid substitute.

## Solution

`compute_real_gry` takes `clean_price`, `coupon_pct`, `maturity_date`, `settlement_date`,
and `rpi_assumption_pct` (the effective forward RPI). It does **not** use `index_ratio`
or `reference_rpi` from the contract at all.

Both fields are stored in `ResolvedInflationContract` for auditability and provenance,
but no downstream analytics calculation depends on them. This means:

- An alternative observed-inflation source (e.g. ONS CHAW) can produce a valid fallback
  row even when `index_ratio` cannot be derived precisely (e.g. `base_rpi` unknown).
- Setting `index_ratio=1.0` with `is_degraded=1` for a degraded CHAW row has no effect
  on the computed GRY — only the forward RPI assumptions affect the output.

When reading the IL analytics path, check `compute_real_gry`'s signature first to
understand which contract fields actually drive computation.
