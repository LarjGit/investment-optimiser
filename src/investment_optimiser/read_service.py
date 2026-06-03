from __future__ import annotations

from dataclasses import dataclass
import sqlite3
from typing import Any, Literal

from investment_optimiser.allocation_runs import AllocationRunRecord, fetch_allocation_run


@dataclass(frozen=True)
class RecommendationBundle:
    view_type: Literal["current", "historical"]
    run_id: int
    record: AllocationRunRecord

    @property
    def resolved_assumptions(self) -> dict[str, Any] | None:
        return self.record.snapshot["policy_inputs"].get("resolved_assumptions")


def fetch_latest_recommendation_bundle(conn: sqlite3.Connection) -> RecommendationBundle:
    row = conn.execute(
        "SELECT id FROM allocation_runs ORDER BY created_at DESC LIMIT 1"
    ).fetchone()
    if row is None:
        raise LookupError("No allocation runs found.")
    run_id = int(row[0])
    return RecommendationBundle(
        view_type="current",
        run_id=run_id,
        record=fetch_allocation_run(conn, run_id),
    )


def fetch_recommendation_bundle_by_id(
    conn: sqlite3.Connection, run_id: int
) -> RecommendationBundle:
    return RecommendationBundle(
        view_type="historical",
        run_id=run_id,
        record=fetch_allocation_run(conn, run_id),
    )


def fetch_latest_two_recommendation_bundles(
    conn: sqlite3.Connection,
) -> tuple[RecommendationBundle, RecommendationBundle | None]:
    rows = conn.execute(
        "SELECT id FROM allocation_runs ORDER BY created_at DESC LIMIT 2"
    ).fetchall()
    if not rows:
        raise LookupError("No allocation runs found.")
    current_id = int(rows[0][0])
    current = RecommendationBundle(
        view_type="current",
        run_id=current_id,
        record=fetch_allocation_run(conn, current_id),
    )
    if len(rows) < 2:
        return current, None
    prior_id = int(rows[1][0])
    prior = RecommendationBundle(
        view_type="historical",
        run_id=prior_id,
        record=fetch_allocation_run(conn, prior_id),
    )
    return current, prior
