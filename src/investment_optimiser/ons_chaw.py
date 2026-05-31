from __future__ import annotations

import calendar
import json
import sqlite3
import urllib.request
from datetime import UTC, date, datetime
from typing import Any

_ONS_CHAW_URL = (
    "https://api.beta.ons.gov.uk/v1/data"
    "?uri=/economy/inflationandpriceindices/timeseries/chaw/mm23"
)
_PROVIDER = "ONS_CHAW"

_MONTH_ABBREVS: dict[str, int] = {
    "JAN": 1, "FEB": 2, "MAR": 3, "APR": 4,
    "MAY": 5, "JUN": 6, "JUL": 7, "AUG": 8,
    "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12,
}


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _fetch_json() -> dict[str, Any]:
    req = urllib.request.Request(
        _ONS_CHAW_URL,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read()
    return json.loads(raw)


def _parse_rows(payload: dict[str, Any], fetched_at: str) -> list[tuple]:
    rows = []
    for month in payload.get("months", []):
        period = month.get("date", "").strip()
        value_str = month.get("value", "").strip()
        if not period or not value_str:
            continue
        try:
            rpi_level = float(value_str)
        except ValueError:
            continue
        rows.append((period, rpi_level, _PROVIDER, fetched_at))
    return rows


def _parse_period(period: str) -> date | None:
    """Parse "YYYY MON" to the first day of that month, or None if unparseable."""
    parts = period.strip().split()
    if len(parts) != 2:
        return None
    try:
        year = int(parts[0])
        month = _MONTH_ABBREVS.get(parts[1].upper())
        if month is None:
            return None
        return date(year, month, 1)
    except ValueError:
        return None


def _lag_year_month(year: int, month: int, lag: int) -> tuple[int, int]:
    """Return the (year, month) that is *lag* months before the given year/month."""
    m = month - lag
    if m <= 0:
        return year - 1, m + 12
    return year, m


# ---------------------------------------------------------------------------
# Public handler
# ---------------------------------------------------------------------------

def ons_chaw_handler(connection: sqlite3.Connection) -> None:
    """Fetch ONS CHAW monthly RPI data and upsert into rpi_monthly_cache."""
    fetched_at = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    payload = _fetch_json()
    rows = _parse_rows(payload, fetched_at)
    connection.executemany(
        """
        INSERT OR REPLACE INTO rpi_monthly_cache (period, rpi_level, provider, fetched_at)
        VALUES (?, ?, ?, ?)
        """,
        rows,
    )


# ---------------------------------------------------------------------------
# Query helpers
# ---------------------------------------------------------------------------

def get_latest_rpi_monthly(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    """Return all ONS_CHAW rows from rpi_monthly_cache, ordered by period."""
    rows = connection.execute(
        """
        SELECT period, rpi_level, provider, fetched_at
        FROM rpi_monthly_cache
        WHERE provider = ?
        ORDER BY period
        """,
        (_PROVIDER,),
    ).fetchall()
    keys = ("period", "rpi_level", "provider", "fetched_at")
    return [dict(zip(keys, row)) for row in rows]


def get_freshness(connection: sqlite3.Connection) -> dict[str, Any] | None:
    """Return provenance/freshness metadata for the latest ONS CHAW fetch, or None."""
    row = connection.execute(
        """
        SELECT MAX(period) AS latest_period, MAX(fetched_at) AS fetched_at, provider
        FROM rpi_monthly_cache
        WHERE provider = ?
        GROUP BY provider
        """,
        (_PROVIDER,),
    ).fetchone()
    if row is None or row[0] is None:
        return None
    return {
        "latest_period": row[0],
        "fetched_at": row[1],
        "provider": row[2],
    }


# ---------------------------------------------------------------------------
# Interpolation and fallback row construction
# ---------------------------------------------------------------------------

def interpolate_reference_rpi(
    rpi_monthly_rows: list[dict[str, Any]],
    settlement_date: date,
) -> float | None:
    """Compute the interpolated reference RPI for a settlement date.

    Applies the standard UK DMO 3-month lag with linear interpolation:
    - start month = settlement_month - 3 (RPI_start)
    - end month   = settlement_month - 2 (RPI_end)
    - Ref_RPI = RPI_start + (d-1) / days_in_settlement_month * (RPI_end - RPI_start)

    Returns None if either lag month is absent from the supplied rows.
    """
    rpi_lookup: dict[tuple[int, int], float] = {}
    for row in rpi_monthly_rows:
        period_date = _parse_period(str(row["period"]))
        if period_date is not None:
            rpi_lookup[(period_date.year, period_date.month)] = float(row["rpi_level"])

    y, m = settlement_date.year, settlement_date.month
    rpi_start = rpi_lookup.get(_lag_year_month(y, m, 3))
    rpi_end = rpi_lookup.get(_lag_year_month(y, m, 2))

    if rpi_start is None or rpi_end is None:
        return None

    d = settlement_date.day
    days_in_month = calendar.monthrange(y, m)[1]
    return rpi_start + (d - 1) / days_in_month * (rpi_end - rpi_start)


def chaw_fallback_observed_row(
    isin: str,
    settlement_date: date,
    rpi_monthly_rows: list[dict[str, Any]],
    base_rpi: float | None,
) -> dict[str, Any] | None:
    """Build an observed_row-compatible dict from CHAW monthly data.

    Returns None if CHAW data is insufficient to interpolate a reference_rpi.
    When ``base_rpi`` is known (derived from D10C history), ``index_ratio`` is
    computed and the row is marked as ``confidence_tier="derived"``.
    When ``base_rpi`` is unknown, ``index_ratio`` is set to 1.0 and the row
    is marked ``is_degraded=1, confidence_tier="partial"``.
    """
    reference_rpi = interpolate_reference_rpi(rpi_monthly_rows, settlement_date)
    if reference_rpi is None:
        return None

    if base_rpi is not None and base_rpi > 0.0:
        index_ratio = reference_rpi / base_rpi
        confidence_tier = "derived"
        is_degraded = 0
    else:
        index_ratio = 1.0
        confidence_tier = "partial"
        is_degraded = 1

    return {
        "isin": isin,
        "settlement_date": settlement_date.isoformat(),
        "instrument_name": "",  # not available from a monthly series
        "index_ratio": index_ratio,
        "reference_rpi": reference_rpi,
        "provider": _PROVIDER,
        "fetched_at": "",  # derived in-memory; no separate fetch timestamp
        "confidence_tier": confidence_tier,
        "is_degraded": is_degraded,
    }
