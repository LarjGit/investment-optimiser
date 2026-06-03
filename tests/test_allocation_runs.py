import json
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from investment_optimiser.db import initialize_database
from investment_optimiser.allocation_runs import (
    AllocationRunRecord,
    dump_allocation_run_snapshot_json,
    fetch_allocation_run,
    insert_allocation_run,
)


def sample_allocation_run_record() -> AllocationRunRecord:
    return AllocationRunRecord(
        created_at="2026-05-18T09:30:00Z",
        policy_version="v1",
        baseline_version="sixty_forty",
        current_snapshot_date="2026-05-17",
        regime_state="defensive",
        scenario_set_name="v1",
        solver_status="optimal",
        fallback_path=None,
        snapshot={
            "schema_version": "v1",
            "policy_inputs": {
                "policy_version": "v1",
                "baseline_version": "sixty_forty",
                "scenario_set_name": "v1",
                "regime_state": "defensive",
                "constraints": [
                    {"name": "minimum_cash_mmf_pct", "value": 5.0}
                ],
                "score_coefficients": {"carry": 0.6, "drawdown": 0.4},
            },
            "current_holdings": {
                "snapshot_date": "2026-05-17",
                "total_market_value_gbp": 100000.0,
                "positions": [
                    {
                        "symbol": "TR68",
                        "name": "Treasury 2068",
                        "asset_type": "gilt_conventional",
                        "market_value_gbp": 45000.0,
                        "weight_pct": 45.0,
                    },
                    {
                        "symbol": "CSH2",
                        "name": "Cash Reserve",
                        "asset_type": "mmf",
                        "market_value_gbp": 55000.0,
                        "weight_pct": 55.0,
                    },
                ],
            },
            "outputs": {
                "solver_status": "optimal",
                "fallback_path": None,
                "recommended_allocations": [
                    {"bucket_name": "gilts", "target_weight_pct": 40.0},
                    {"bucket_name": "cash_mmf", "target_weight_pct": 60.0},
                ],
                "scenario_results": [
                    {
                        "scenario_name": "stagflation",
                        "portfolio_value_gbp": 97250.0,
                    }
                ],
            },
            "diagnostics": {
                "binding_constraints": ["minimum_cash_mmf_pct"],
                "warnings": [],
                "notes": ["Kept a higher cash sleeve due to scenario floor."],
            },
        },
    )


def test_insert_and_fetch_allocation_run_round_trips(tmp_path: Path) -> None:
    db_path = tmp_path / "allocation_runs.db"
    initialize_database(f"sqlite:///{db_path.as_posix()}")
    record = sample_allocation_run_record()

    with sqlite3.connect(db_path) as connection:
        allocation_run_id = insert_allocation_run(connection, record)
        connection.commit()

    with sqlite3.connect(db_path) as connection:
        stored_record = fetch_allocation_run(connection, allocation_run_id)

    assert stored_record == record


def test_dump_allocation_run_snapshot_json_is_canonical_and_round_trips() -> None:
    record = sample_allocation_run_record()

    dumped_snapshot = dump_allocation_run_snapshot_json(record.snapshot)

    assert dumped_snapshot == json.dumps(
        record.snapshot,
        sort_keys=True,
        separators=(",", ":"),
    )
    assert json.loads(dumped_snapshot) == record.snapshot


def test_snapshot_with_inflation_inputs_round_trips(tmp_path: Path) -> None:
    """inflation_inputs inside policy_inputs survives insert → fetch."""
    db_path = tmp_path / "allocation_runs.db"
    initialize_database(f"sqlite:///{db_path.as_posix()}")
    record = sample_allocation_run_record()

    # Inject inflation_inputs into policy_inputs
    snapshot_with_inflation = dict(record.snapshot)
    policy_inputs_with_inflation = dict(snapshot_with_inflation["policy_inputs"])
    policy_inputs_with_inflation["inflation_inputs"] = {
        "forward_rpi_pre_2030_pct": 3.0,
        "forward_rpi_post_2030_pct": 2.5,
        "observed_as_of_date": "2026-05-27",
        "observed_provider": "DMO_D10C",
        "observed_confidence_tier": "authoritative",
        "observed_is_degraded": False,
    }
    snapshot_with_inflation["policy_inputs"] = policy_inputs_with_inflation
    enriched_record = replace(record, snapshot=snapshot_with_inflation)

    with sqlite3.connect(db_path) as connection:
        run_id = insert_allocation_run(connection, enriched_record)
        connection.commit()

    with sqlite3.connect(db_path) as connection:
        stored = fetch_allocation_run(connection, run_id)

    assert stored == enriched_record
    infl = stored.snapshot["policy_inputs"]["inflation_inputs"]
    assert infl["forward_rpi_pre_2030_pct"] == pytest.approx(3.0)
    assert infl["observed_as_of_date"] == "2026-05-27"


def _sample_v2_record() -> AllocationRunRecord:
    """v2 snapshot with resolved_assumptions block."""
    resolved_assumptions = {
        "turnover_limit_pct_by_regime": {"constructive": 10.0, "normal": 50.0, "defensive": 25.0},
        "duration_floor_years": 2.0,
        "duration_ceiling_years": 8.0,
        "liquidity_concentration_10y_plus_pct": 35.0,
        "friction_thresholds": {
            "commission_gbp": 3.99,
            "expected_hold_period_years": 2.0,
            "spread_bps_by_friction_class": {
                "conventional_gilts": 5.0,
                "index_linked_gilts": 8.0,
                "equities_and_investment_trusts": 10.0,
                "cash_and_mmf": 0.0,
            },
        },
        "scenario_shocks_by_id": {
            "rates_up_parallel": {"nominal_curve_parallel_bps": 100.0},
        },
        "benchmark_ticker": "SWRD.L",
    }
    base = sample_allocation_run_record()
    snapshot = dict(base.snapshot)
    snapshot["schema_version"] = "v2"
    policy_inputs = dict(snapshot["policy_inputs"])
    policy_inputs["resolved_assumptions"] = resolved_assumptions
    snapshot["policy_inputs"] = policy_inputs
    return replace(base, snapshot=snapshot)


def test_v2_snapshot_round_trips(tmp_path: Path) -> None:
    db_path = tmp_path / "allocation_runs.db"
    initialize_database(f"sqlite:///{db_path.as_posix()}")
    record = _sample_v2_record()

    with sqlite3.connect(db_path) as connection:
        run_id = insert_allocation_run(connection, record)
        connection.commit()

    with sqlite3.connect(db_path) as connection:
        stored = fetch_allocation_run(connection, run_id)

    assert stored == record
    ra = stored.snapshot["policy_inputs"]["resolved_assumptions"]
    assert ra["duration_floor_years"] == 2.0
    assert ra["benchmark_ticker"] == "SWRD.L"
    assert ra["turnover_limit_pct_by_regime"]["normal"] == 50.0


def test_v1_snapshot_backward_compat(tmp_path: Path) -> None:
    """Existing v1 snapshots must load without error after schema bump to v2."""
    db_path = tmp_path / "allocation_runs.db"
    initialize_database(f"sqlite:///{db_path.as_posix()}")
    record = sample_allocation_run_record()
    assert record.snapshot["schema_version"] == "v1"
    assert "resolved_assumptions" not in record.snapshot["policy_inputs"]

    with sqlite3.connect(db_path) as connection:
        run_id = insert_allocation_run(connection, record)
        connection.commit()

    with sqlite3.connect(db_path) as connection:
        stored = fetch_allocation_run(connection, run_id)

    assert stored == record
    assert "resolved_assumptions" not in stored.snapshot["policy_inputs"]


def test_unknown_schema_version_is_rejected() -> None:
    record = sample_allocation_run_record()
    bad_snapshot = dict(record.snapshot)
    bad_snapshot["schema_version"] = "v99"
    bad_record = replace(record, snapshot=bad_snapshot)

    with pytest.raises(ValueError, match="schema_version"):
        dump_allocation_run_snapshot_json(bad_record.snapshot)


def test_insert_allocation_run_rejects_mismatched_scalar_metadata(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "allocation_runs.db"
    initialize_database(f"sqlite:///{db_path.as_posix()}")
    record = sample_allocation_run_record()
    mismatched_snapshot = dict(record.snapshot)
    mismatched_policy_inputs = dict(mismatched_snapshot["policy_inputs"])
    mismatched_policy_inputs["policy_version"] = "v2"
    mismatched_snapshot["policy_inputs"] = mismatched_policy_inputs
    invalid_record = replace(record, snapshot=mismatched_snapshot)

    with sqlite3.connect(db_path) as connection:
        with pytest.raises(ValueError, match="policy_version"):
            insert_allocation_run(connection, invalid_record)
