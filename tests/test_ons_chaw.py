from __future__ import annotations

import json
import sqlite3
import urllib.error
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from investment_optimiser.db import initialize_database


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _mock_urlopen(body: bytes) -> MagicMock:
    resp = MagicMock()
    resp.read.return_value = body
    resp.__enter__ = lambda s: s
    resp.__exit__ = MagicMock(return_value=False)
    return resp


def _setup_db(tmp_path: Path) -> Path:
    db_path = tmp_path / "test.db"
    initialize_database(f"sqlite:///{db_path.as_posix()}")
    return db_path


# ---------------------------------------------------------------------------
# Sample JSON fixtures
# ---------------------------------------------------------------------------

_TWO_MONTH_RESPONSE = json.dumps({
    "months": [
        {"date": "2026 FEB", "value": "407.80000", "month": "FEB"},
        {"date": "2026 MAR", "value": "408.60000", "month": "MAR"},
    ]
}).encode()

_THREE_MONTH_RESPONSE = json.dumps({
    "months": [
        {"date": "2026 FEB", "value": "407.80000", "month": "FEB"},
        {"date": "2026 MAR", "value": "408.60000", "month": "MAR"},
        {"date": "2026 APR", "value": "409.10000", "month": "APR"},
    ]
}).encode()

_RESPONSE_WITH_EMPTY_VALUE = json.dumps({
    "months": [
        {"date": "2026 FEB", "value": "407.80000", "month": "FEB"},
        {"date": "2026 MAR", "value": "", "month": "MAR"},       # empty — skip
        {"date": "2026 APR", "value": "409.10000", "month": "APR"},
    ]
}).encode()


# ---------------------------------------------------------------------------
# Test 1: handler inserts rows with correct field values (tracer bullet)
# ---------------------------------------------------------------------------

def test_ons_chaw_handler_inserts_rows(tmp_path: Path) -> None:
    from investment_optimiser.ons_chaw import ons_chaw_handler

    db_path = _setup_db(tmp_path)

    with patch("urllib.request.urlopen", return_value=_mock_urlopen(_TWO_MONTH_RESPONSE)):
        with sqlite3.connect(db_path) as conn:
            ons_chaw_handler(conn)

    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            "SELECT period, rpi_level, provider FROM rpi_monthly_cache ORDER BY period"
        ).fetchall()

    assert len(rows) == 2
    assert rows[0] == ("2026 FEB", pytest.approx(407.8), "ONS_CHAW")
    assert rows[1] == ("2026 MAR", pytest.approx(408.6), "ONS_CHAW")


# ---------------------------------------------------------------------------
# Test 2: idempotent re-run (upsert, not duplicate)
# ---------------------------------------------------------------------------

def test_ons_chaw_handler_idempotent_rerun(tmp_path: Path) -> None:
    from investment_optimiser.ons_chaw import ons_chaw_handler

    db_path = _setup_db(tmp_path)

    with patch("urllib.request.urlopen", return_value=_mock_urlopen(_TWO_MONTH_RESPONSE)):
        with sqlite3.connect(db_path) as conn:
            ons_chaw_handler(conn)

    with patch("urllib.request.urlopen", return_value=_mock_urlopen(_TWO_MONTH_RESPONSE)):
        with sqlite3.connect(db_path) as conn:
            ons_chaw_handler(conn)

    with sqlite3.connect(db_path) as conn:
        count = conn.execute("SELECT COUNT(*) FROM rpi_monthly_cache").fetchone()[0]

    assert count == 2


# ---------------------------------------------------------------------------
# Test 3: HTTP error propagates; table stays empty
# ---------------------------------------------------------------------------

def test_ons_chaw_handler_propagates_http_error(tmp_path: Path) -> None:
    from investment_optimiser.ons_chaw import ons_chaw_handler

    db_path = _setup_db(tmp_path)
    error = urllib.error.URLError(reason="connection refused")

    with patch("urllib.request.urlopen", side_effect=error):
        with sqlite3.connect(db_path) as conn:
            with pytest.raises(urllib.error.URLError):
                ons_chaw_handler(conn)

    with sqlite3.connect(db_path) as conn:
        count = conn.execute("SELECT COUNT(*) FROM rpi_monthly_cache").fetchone()[0]
    assert count == 0


# ---------------------------------------------------------------------------
# Test 4: months with empty value string are skipped
# ---------------------------------------------------------------------------

def test_ons_chaw_handler_skips_empty_value_rows(tmp_path: Path) -> None:
    from investment_optimiser.ons_chaw import ons_chaw_handler

    db_path = _setup_db(tmp_path)

    with patch("urllib.request.urlopen", return_value=_mock_urlopen(_RESPONSE_WITH_EMPTY_VALUE)):
        with sqlite3.connect(db_path) as conn:
            ons_chaw_handler(conn)

    with sqlite3.connect(db_path) as conn:
        periods = [
            r[0] for r in conn.execute(
                "SELECT period FROM rpi_monthly_cache ORDER BY period"
            ).fetchall()
        ]

    assert periods == ["2026 APR", "2026 FEB"]
    assert "2026 MAR" not in periods


# ---------------------------------------------------------------------------
# Test 5: get_freshness returns None on empty DB
# ---------------------------------------------------------------------------

def test_get_freshness_returns_none_when_empty(tmp_path: Path) -> None:
    from investment_optimiser.ons_chaw import get_freshness

    db_path = _setup_db(tmp_path)

    with sqlite3.connect(db_path) as conn:
        result = get_freshness(conn)

    assert result is None


# ---------------------------------------------------------------------------
# Test 6: get_freshness returns correct metadata after a handler run
# ---------------------------------------------------------------------------

def test_get_freshness_returns_correct_metadata(tmp_path: Path) -> None:
    from investment_optimiser.ons_chaw import ons_chaw_handler, get_freshness

    db_path = _setup_db(tmp_path)

    with patch("urllib.request.urlopen", return_value=_mock_urlopen(_TWO_MONTH_RESPONSE)):
        with sqlite3.connect(db_path) as conn:
            ons_chaw_handler(conn)

    with sqlite3.connect(db_path) as conn:
        result = get_freshness(conn)

    assert result is not None
    assert result["latest_period"] == "2026 MAR"
    assert result["provider"] == "ONS_CHAW"
    assert result["fetched_at"]   # non-empty UTC timestamp


# ---------------------------------------------------------------------------
# Test 7: interpolate_reference_rpi happy path
# ---------------------------------------------------------------------------

def test_interpolate_reference_rpi_happy_path() -> None:
    from investment_optimiser.ons_chaw import interpolate_reference_rpi

    # Settlement date: 2026-05-27
    # M-3 = Feb 2026 → RPI = 407.8
    # M-2 = Mar 2026 → RPI = 408.6
    # days_in_May = 31
    # Ref_RPI = 407.8 + (27-1)/31 * (408.6 - 407.8)
    #         = 407.8 + 26/31 * 0.8
    #         = 407.8 + 0.6709...
    #         ≈ 408.471
    rows = [
        {"period": "2026 FEB", "rpi_level": 407.8},
        {"period": "2026 MAR", "rpi_level": 408.6},
    ]
    result = interpolate_reference_rpi(rows, date(2026, 5, 27))

    expected = 407.8 + (26 / 31) * 0.8
    assert result == pytest.approx(expected, rel=1e-6)


# ---------------------------------------------------------------------------
# Test 8: interpolate_reference_rpi returns None when lag month is missing
# ---------------------------------------------------------------------------

def test_interpolate_reference_rpi_returns_none_when_lag_month_missing() -> None:
    from investment_optimiser.ons_chaw import interpolate_reference_rpi

    # Only March available — Feb (M-3 for May) is missing
    rows = [{"period": "2026 MAR", "rpi_level": 408.6}]
    result = interpolate_reference_rpi(rows, date(2026, 5, 27))

    assert result is None


# ---------------------------------------------------------------------------
# Test 9: chaw_fallback_observed_row with known base_rpi
# ---------------------------------------------------------------------------

def test_chaw_fallback_observed_row_with_base_rpi() -> None:
    from investment_optimiser.ons_chaw import chaw_fallback_observed_row

    rpi_monthly = [
        {"period": "2026 FEB", "rpi_level": 407.8},
        {"period": "2026 MAR", "rpi_level": 408.6},
    ]
    base_rpi = 279.6  # typical gilt constant (reference_rpi / index_ratio)
    row = chaw_fallback_observed_row(
        isin="GB00BZ1NTB69",
        settlement_date=date(2026, 5, 27),
        rpi_monthly_rows=rpi_monthly,
        base_rpi=base_rpi,
    )

    assert row is not None
    assert row["provider"] == "ONS_CHAW"
    assert row["is_degraded"] == 0
    assert row["confidence_tier"] == "derived"
    assert row["reference_rpi"] == pytest.approx(407.8 + (26 / 31) * 0.8, rel=1e-6)
    assert row["index_ratio"] == pytest.approx(row["reference_rpi"] / base_rpi, rel=1e-6)
    assert row["isin"] == "GB00BZ1NTB69"


# ---------------------------------------------------------------------------
# Test 10: chaw_fallback_observed_row without base_rpi → degraded
# ---------------------------------------------------------------------------

def test_chaw_fallback_observed_row_without_base_rpi() -> None:
    from investment_optimiser.ons_chaw import chaw_fallback_observed_row

    rpi_monthly = [
        {"period": "2026 FEB", "rpi_level": 407.8},
        {"period": "2026 MAR", "rpi_level": 408.6},
    ]
    row = chaw_fallback_observed_row(
        isin="GB00BZ1NTB69",
        settlement_date=date(2026, 5, 27),
        rpi_monthly_rows=rpi_monthly,
        base_rpi=None,
    )

    assert row is not None
    assert row["provider"] == "ONS_CHAW"
    assert row["is_degraded"] == 1
    assert row["confidence_tier"] == "partial"
    assert row["index_ratio"] == pytest.approx(1.0)
    assert row["reference_rpi"] == pytest.approx(407.8 + (26 / 31) * 0.8, rel=1e-6)
