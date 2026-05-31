---
title: "ONS Beta API v0 is retired; CHAW requires the v1 data?uri= endpoint"
tags: [ons, chaw, inflation, market-data]
date: 2026-05-31
---

## Problem

Many blog posts, Python wrappers, and tutorials target the old ONS API form:
`https://api.ons.gov.uk/timeseries/CHAW/dataset/MM23/data`
or the aggregated-search data suffix on `www.ons.gov.uk`.

Both are retired and return errors or 404s.

## Solution

The current ONS Beta API v1 endpoint for CHAW is:

```
https://api.beta.ons.gov.uk/v1/data?uri=/economy/inflationandpriceindices/timeseries/chaw/mm23
```

Response shape: JSON with a `months` array. Each element has:
- `date`: `"YYYY MON"` (e.g., `"2026 APR"`) — NOT ISO 8601
- `value`: string representation of the RPI level (e.g., `"409.10000"`); can be `""` for
  missing months — guard against `float("")` with a blank-string check before casting

No authentication required. Standard `urllib.request.urlopen` with a 30-second timeout
is sufficient; no gzip decompression needed (unlike the DMO D10C XML feed).

See `src/investment_optimiser/ons_chaw.py` for the working implementation.
