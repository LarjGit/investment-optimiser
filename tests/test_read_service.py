import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from investment_optimiser.db import initialize_database
from investment_optimiser.allocation_runs import (
    AllocationRunRecord,
    insert_allocation_run,
)
from investment_optimiser.read_service import (
    fetch_latest_recommendation_bundle,
    fetch_recommendation_bundle_by_id,
    fetch_latest_two_recommendation_bundles,
)


def _sample_record(created_at: str = "2026-05-18T09:30:00Z") -> AllocationRunRecord:
    return AllocationRunRecord(
        created_at=created_at,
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
                "constraints": [{"name": "minimum_cash_mmf_pct", "value": 5.0}],
                "score_coefficients": {"carry": 0.6, "drawdown": 0.4},
            },
            "current_holdings": {
                "snapshot_date": "2026-05-17",
                "total_market_value_gbp": 100000.0,
                "positions": [],
            },
            "outputs": {
                "solver_status": "optimal",
                "fallback_path": None,
                "recommended_allocations": [
                    {"bucket_name": "gilts", "target_weight_pct": 40.0},
                ],
                "scenario_results": [],
            },
            "diagnostics": {
                "binding_constraints": [],
                "warnings": [],
                "notes": [],
            },
        },
    )


@pytest.fixture
def db(tmp_path: Path):
    db_path = tmp_path / "test.db"
    initialize_database(f"sqlite:///{db_path.as_posix()}")
    conn = sqlite3.connect(db_path)
    yield conn
    conn.close()


def test_fetch_latest_returns_current_bundle(db):
    record = _sample_record()
    run_id = insert_allocation_run(db, record)
    db.commit()

    bundle = fetch_latest_recommendation_bundle(db)

    assert bundle.view_type == "current"
    assert bundle.run_id == run_id
    assert bundle.record == record


def test_fetch_latest_raises_when_no_runs(db):
    with pytest.raises(LookupError):
        fetch_latest_recommendation_bundle(db)


def test_fetch_by_id_returns_historical_bundle(db):
    record = _sample_record()
    run_id = insert_allocation_run(db, record)
    db.commit()

    bundle = fetch_recommendation_bundle_by_id(db, run_id)

    assert bundle.view_type == "historical"
    assert bundle.run_id == run_id
    assert bundle.record == record


def test_fetch_by_id_raises_for_missing_run(db):
    with pytest.raises(LookupError):
        fetch_recommendation_bundle_by_id(db, 9999)


def test_fetch_latest_two_returns_current_and_prior(db):
    older_id = insert_allocation_run(db, _sample_record(created_at="2026-05-17T08:00:00Z"))
    newer_id = insert_allocation_run(db, _sample_record(created_at="2026-05-18T09:30:00Z"))
    db.commit()

    current, prior = fetch_latest_two_recommendation_bundles(db)

    assert current.view_type == "current"
    assert current.run_id == newer_id
    assert prior.view_type == "historical"
    assert prior.run_id == older_id


def test_fetch_latest_two_prior_is_none_when_only_one_run(db):
    insert_allocation_run(db, _sample_record())
    db.commit()

    current, prior = fetch_latest_two_recommendation_bundles(db)

    assert current.view_type == "current"
    assert prior is None


def test_v1_snapshot_without_inflation_inputs_deserialises(db):
    record = _sample_record()
    assert "inflation_inputs" not in record.snapshot["policy_inputs"]
    insert_allocation_run(db, record)
    db.commit()

    bundle = fetch_latest_recommendation_bundle(db)

    assert bundle.record == record
    assert "inflation_inputs" not in bundle.record.snapshot["policy_inputs"]


def _sample_v2_record(created_at: str = "2026-05-18T09:30:00Z") -> AllocationRunRecord:
    base = _sample_record(created_at)
    resolved_assumptions = {
        "turnover_limit_pct_by_regime": {"normal": 50.0},
        "duration_floor_years": 2.0,
        "duration_ceiling_years": 8.0,
        "liquidity_concentration_10y_plus_pct": 35.0,
        "friction_thresholds": {"commission_gbp": 3.99},
        "scenario_shocks_by_id": {},
        "benchmark_ticker": "SWRD.L",
    }
    snapshot = dict(base.snapshot)
    snapshot["schema_version"] = "v2"
    policy_inputs = dict(snapshot["policy_inputs"])
    policy_inputs["resolved_assumptions"] = resolved_assumptions
    snapshot["policy_inputs"] = policy_inputs
    return replace(base, snapshot=snapshot)


def test_bundle_exposes_resolved_assumptions_for_v2(db):
    record = _sample_v2_record()
    run_id = insert_allocation_run(db, record)
    db.commit()

    bundle = fetch_recommendation_bundle_by_id(db, run_id)

    ra = bundle.resolved_assumptions
    assert ra is not None
    assert ra["benchmark_ticker"] == "SWRD.L"
    assert ra["duration_floor_years"] == 2.0


def test_bundle_resolved_assumptions_is_none_for_v1(db):
    record = _sample_record()
    insert_allocation_run(db, record)
    db.commit()

    bundle = fetch_latest_recommendation_bundle(db)

    assert bundle.resolved_assumptions is None


def test_fetch_functions_are_read_only(db):
    run_id = insert_allocation_run(db, _sample_record())
    db.commit()

    def row_count() -> int:
        return db.execute("SELECT COUNT(*) FROM allocation_runs").fetchone()[0]

    before = row_count()
    fetch_latest_recommendation_bundle(db)
    fetch_recommendation_bundle_by_id(db, run_id)
    fetch_latest_two_recommendation_bundles(db)

    assert row_count() == before
