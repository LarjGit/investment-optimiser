from __future__ import annotations

from datetime import date

import pytest

from investment_optimiser.observed_inflation_resolver import (
    InflationResolutionError,
    ResolvedInflationContract,
    resolve_il_contract,
)

_ISIN = "GB00BZ1NTB69"
_SETTLEMENT = date(2026, 5, 27)
_MATURITY_POST_2030 = date(2040, 11, 22)
_MATURITY_PRE_2030 = date(2028, 3, 22)

_OBSERVED_ROW = {
    "isin": _ISIN,
    "settlement_date": "2026-05-27",
    "instrument_name": "0 1/8% Index-linked Treasury Gilt 2028",
    "index_ratio": 1.46186,
    "reference_rpi": 408.2,
    "provider": "DMO_D10C",
    "fetched_at": "2026-05-27T08:00:00Z",
    "confidence_tier": "authoritative",
    "is_degraded": 0,
}


# ---------------------------------------------------------------------------
# Test 1 — Tracer bullet: happy path returns a ResolvedInflationContract
# ---------------------------------------------------------------------------

def test_resolve_returns_contract_when_all_inputs_present() -> None:
    result = resolve_il_contract(
        isin=_ISIN,
        settlement_date=_SETTLEMENT,
        maturity_date=_MATURITY_POST_2030,
        observed_row=_OBSERVED_ROW,
        forward_rpi_pre_2030_pct=3.0,
        forward_rpi_post_2030_pct=2.5,
    )

    assert isinstance(result, ResolvedInflationContract)
    assert result.isin == _ISIN
    assert result.index_ratio == pytest.approx(1.46186)
    assert result.reference_rpi == pytest.approx(408.2)
    assert result.observed_provider == "DMO_D10C"
    assert result.forward_rpi_pre_2030_pct == pytest.approx(3.0)
    assert result.forward_rpi_post_2030_pct == pytest.approx(2.5)
    assert 2.5 <= result.effective_forward_rpi_pct <= 3.0


# ---------------------------------------------------------------------------
# Test 2 — Fail-closed: no observed row
# ---------------------------------------------------------------------------

def test_resolve_fails_closed_when_observed_row_is_none() -> None:
    result = resolve_il_contract(
        isin=_ISIN,
        settlement_date=_SETTLEMENT,
        maturity_date=_MATURITY_POST_2030,
        observed_row=None,
        forward_rpi_pre_2030_pct=3.0,
        forward_rpi_post_2030_pct=2.5,
    )

    assert isinstance(result, InflationResolutionError)
    assert result.isin == _ISIN
    assert _ISIN in result.warning


# ---------------------------------------------------------------------------
# Test 3 — Fail-closed: pre_2030 is None
# ---------------------------------------------------------------------------

def test_resolve_fails_closed_when_pre_2030_is_none() -> None:
    result = resolve_il_contract(
        isin=_ISIN,
        settlement_date=_SETTLEMENT,
        maturity_date=_MATURITY_POST_2030,
        observed_row=_OBSERVED_ROW,
        forward_rpi_pre_2030_pct=None,
        forward_rpi_post_2030_pct=2.5,
    )

    assert isinstance(result, InflationResolutionError)
    assert result.isin == _ISIN


# ---------------------------------------------------------------------------
# Test 4 — Fail-closed: post_2030 is None
# ---------------------------------------------------------------------------

def test_resolve_fails_closed_when_post_2030_is_none() -> None:
    result = resolve_il_contract(
        isin=_ISIN,
        settlement_date=_SETTLEMENT,
        maturity_date=_MATURITY_POST_2030,
        observed_row=_OBSERVED_ROW,
        forward_rpi_pre_2030_pct=3.0,
        forward_rpi_post_2030_pct=None,
    )

    assert isinstance(result, InflationResolutionError)
    assert result.isin == _ISIN


# ---------------------------------------------------------------------------
# Test 5 — Fail-closed: pre_2030 is zero (invalid)
# ---------------------------------------------------------------------------

def test_resolve_fails_closed_when_pre_2030_is_zero() -> None:
    result = resolve_il_contract(
        isin=_ISIN,
        settlement_date=_SETTLEMENT,
        maturity_date=_MATURITY_POST_2030,
        observed_row=_OBSERVED_ROW,
        forward_rpi_pre_2030_pct=0.0,
        forward_rpi_post_2030_pct=2.5,
    )

    assert isinstance(result, InflationResolutionError)


# ---------------------------------------------------------------------------
# Test 6 — Effective RPI: gilt maturing before alignment date uses pre_2030
# ---------------------------------------------------------------------------

def test_effective_forward_rpi_uses_pre_2030_for_gilt_maturing_before_alignment() -> None:
    result = resolve_il_contract(
        isin=_ISIN,
        settlement_date=_SETTLEMENT,
        maturity_date=_MATURITY_PRE_2030,
        observed_row=_OBSERVED_ROW,
        forward_rpi_pre_2030_pct=3.0,
        forward_rpi_post_2030_pct=2.5,
    )

    assert isinstance(result, ResolvedInflationContract)
    assert result.effective_forward_rpi_pct == pytest.approx(3.0)


# ---------------------------------------------------------------------------
# Test 7 — Effective RPI: settlement is after alignment date → post_2030 only
# ---------------------------------------------------------------------------

def test_effective_forward_rpi_uses_post_2030_when_settlement_is_after_alignment() -> None:
    result = resolve_il_contract(
        isin=_ISIN,
        settlement_date=date(2031, 3, 15),
        maturity_date=date(2055, 11, 22),
        observed_row=_OBSERVED_ROW,
        forward_rpi_pre_2030_pct=3.0,
        forward_rpi_post_2030_pct=2.5,
    )

    assert isinstance(result, ResolvedInflationContract)
    assert result.effective_forward_rpi_pct == pytest.approx(2.5)


# ---------------------------------------------------------------------------
# Test 8 — Effective RPI: straddling 2030 produces a blend between pre and post
# ---------------------------------------------------------------------------

def test_effective_forward_rpi_blends_for_gilt_straddling_alignment_date() -> None:
    # Settlement May 2026, maturity Nov 2040 (~14.5 years total)
    # Pre-2030 window: May 2026 → Jan 2030 ≈ 3.7 years
    # Post-2030 window: ≈ 10.8 years
    # Expected effective rate is between pre(3.0) and post(2.5), closer to post
    result = resolve_il_contract(
        isin=_ISIN,
        settlement_date=date(2026, 5, 27),
        maturity_date=date(2040, 11, 22),
        observed_row=_OBSERVED_ROW,
        forward_rpi_pre_2030_pct=3.0,
        forward_rpi_post_2030_pct=2.5,
    )

    assert isinstance(result, ResolvedInflationContract)
    assert 2.5 < result.effective_forward_rpi_pct < 3.0
    # Closer to post_2030 because most of the gilt life is post-2030
    assert result.effective_forward_rpi_pct < 2.75


# ---------------------------------------------------------------------------
# Test 9 — Resolver accepts an ONS_CHAW-provider observed_row
# ---------------------------------------------------------------------------

def test_resolve_accepts_ons_chaw_provider_row() -> None:
    from investment_optimiser.ons_chaw import chaw_fallback_observed_row

    rpi_monthly = [
        {"period": "2026 FEB", "rpi_level": 407.8},
        {"period": "2026 MAR", "rpi_level": 408.6},
    ]
    base_rpi = 279.6
    chaw_row = chaw_fallback_observed_row(
        isin=_ISIN,
        settlement_date=_SETTLEMENT,
        rpi_monthly_rows=rpi_monthly,
        base_rpi=base_rpi,
    )

    result = resolve_il_contract(
        isin=_ISIN,
        settlement_date=_SETTLEMENT,
        maturity_date=_MATURITY_POST_2030,
        observed_row=chaw_row,
        forward_rpi_pre_2030_pct=3.0,
        forward_rpi_post_2030_pct=2.5,
    )

    assert isinstance(result, ResolvedInflationContract)
    assert result.observed_provider == "ONS_CHAW"
    assert result.is_degraded is False
    assert result.confidence_tier == "derived" if hasattr(result, "confidence_tier") else True
    assert 2.5 <= result.effective_forward_rpi_pct <= 3.0


# ---------------------------------------------------------------------------
# Test 10 — Contract consistency: D10C and CHAW paths agree on effective RPI
# ---------------------------------------------------------------------------

def test_contract_consistency_d10c_and_chaw_paths() -> None:
    """Both source paths produce the same effective_forward_rpi_pct for the same gilt."""
    from investment_optimiser.ons_chaw import chaw_fallback_observed_row

    # Build a CHAW row that matches the D10C fixture's reference_rpi closely
    # D10C has reference_rpi=408.2, base_rpi = 408.2 / 1.46186 ≈ 279.24
    base_rpi = _OBSERVED_ROW["reference_rpi"] / _OBSERVED_ROW["index_ratio"]

    # CHAW monthly data that interpolates to ≈408.2 for May 27 settlement
    # Ref_RPI = rpi_feb + (26/31) * (rpi_mar - rpi_feb) = 408.2
    # Pick rpi_feb=407.8, solve: rpi_mar = 408.2 + (31/26) * (408.2 - 407.8) = 408.2 + 0.476... ≈ 408.677
    rpi_monthly = [
        {"period": "2026 FEB", "rpi_level": 407.8},
        {"period": "2026 MAR", "rpi_level": 408.677},
    ]
    chaw_row = chaw_fallback_observed_row(
        isin=_ISIN,
        settlement_date=_SETTLEMENT,
        rpi_monthly_rows=rpi_monthly,
        base_rpi=base_rpi,
    )

    result_d10c = resolve_il_contract(
        isin=_ISIN,
        settlement_date=_SETTLEMENT,
        maturity_date=_MATURITY_POST_2030,
        observed_row=_OBSERVED_ROW,
        forward_rpi_pre_2030_pct=3.0,
        forward_rpi_post_2030_pct=2.5,
    )
    result_chaw = resolve_il_contract(
        isin=_ISIN,
        settlement_date=_SETTLEMENT,
        maturity_date=_MATURITY_POST_2030,
        observed_row=chaw_row,
        forward_rpi_pre_2030_pct=3.0,
        forward_rpi_post_2030_pct=2.5,
    )

    assert isinstance(result_d10c, ResolvedInflationContract)
    assert isinstance(result_chaw, ResolvedInflationContract)
    # Forward assumptions are identical → effective RPI must be identical
    assert result_d10c.effective_forward_rpi_pct == pytest.approx(
        result_chaw.effective_forward_rpi_pct
    )
