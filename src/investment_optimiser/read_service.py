from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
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


@dataclass(frozen=True)
class SourceFreshnessEntry:
    source: str
    last_refresh_at: str | None
    status: str | None
    health: str


@dataclass(frozen=True)
class DmoD10cMeta:
    fetched_at: str | None
    confidence_tier: str | None
    is_degraded: bool | None
    gilt_count: int | None
    as_of_date: str | None


@dataclass(frozen=True)
class OnsChawMeta:
    latest_period: str | None
    fetched_at: str | None


@dataclass(frozen=True)
class FreshnessProvenanceBundle:
    sources: tuple[SourceFreshnessEntry, ...]
    dmo_d10c: DmoD10cMeta
    ons_chaw: OnsChawMeta


def _health(status: str, finished_at: str | None, threshold_hours: int) -> str:
    if status == "failed":
        return "failed"
    if finished_at is None:
        return "stale"
    try:
        ts = datetime.fromisoformat(finished_at.replace("Z", "+00:00"))
        age_hours = (datetime.now(timezone.utc) - ts).total_seconds() / 3600
        return "healthy" if age_hours <= threshold_hours else "stale"
    except ValueError:
        return "stale"


def fetch_freshness_provenance_bundle(
    conn: sqlite3.Connection,
    freshness_threshold_hours: int = 24,
) -> FreshnessProvenanceBundle:
    cur = conn.cursor()
    cur.row_factory = sqlite3.Row

    cur.execute(
        "SELECT source, status, finished_at"
        " FROM refresh_log"
        " WHERE id IN (SELECT MAX(id) FROM refresh_log GROUP BY source)"
        " ORDER BY source"
    )
    sources = tuple(
        SourceFreshnessEntry(
            source=row["source"],
            last_refresh_at=row["finished_at"],
            status=row["status"],
            health=_health(row["status"], row["finished_at"], freshness_threshold_hours),
        )
        for row in cur.fetchall()
    )

    cur.execute(
        "SELECT MAX(fetched_at) AS fetched_at,"
        " MAX(settlement_date) AS as_of_date,"
        " COUNT(DISTINCT isin) AS gilt_count,"
        " (SELECT confidence_tier FROM observed_inflation_cache"
        "  WHERE provider = 'DMO_D10C' ORDER BY fetched_at DESC LIMIT 1) AS confidence_tier,"
        " (SELECT is_degraded FROM observed_inflation_cache"
        "  WHERE provider = 'DMO_D10C' ORDER BY fetched_at DESC LIMIT 1) AS is_degraded"
        " FROM observed_inflation_cache"
        " WHERE provider = 'DMO_D10C'"
    )
    d10c_row = cur.fetchone()
    if d10c_row["fetched_at"] is None:
        dmo_d10c = DmoD10cMeta(
            fetched_at=None, confidence_tier=None, is_degraded=None,
            gilt_count=None, as_of_date=None,
        )
    else:
        raw_degraded = d10c_row["is_degraded"]
        dmo_d10c = DmoD10cMeta(
            fetched_at=d10c_row["fetched_at"],
            confidence_tier=d10c_row["confidence_tier"],
            is_degraded=bool(raw_degraded) if raw_degraded is not None else None,
            gilt_count=int(d10c_row["gilt_count"]),
            as_of_date=d10c_row["as_of_date"],
        )

    cur.execute(
        "SELECT MAX(fetched_at) AS fetched_at, MAX(period) AS latest_period"
        " FROM rpi_monthly_cache"
        " WHERE provider = 'ONS_CHAW'"
    )
    chaw_row = cur.fetchone()
    ons_chaw = OnsChawMeta(
        fetched_at=chaw_row["fetched_at"],
        latest_period=chaw_row["latest_period"],
    )

    return FreshnessProvenanceBundle(sources=sources, dmo_d10c=dmo_d10c, ons_chaw=ons_chaw)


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
