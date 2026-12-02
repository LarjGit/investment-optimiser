# Repository Guidance

## Workbench rules

This project follows `C:\workbench\ops\PROJECTS-ACROSS-PCS.md`: one way of working for every project on every PC. Code is in git; data is in `G:\My Drive\workbench-data\<project>`, found through the `WORKBENCH_DATA` Windows setting; keys stay on each PC. Read it before moving or adding data, or installing Python add-ons. Project status and decisions go in this file (committed and pushed), not in Claude's memory.

**Where this project's data lives:** On Drive (moved 2026-11-30): `<WORKBENCH_DATA>\investment-optimiser\data\` holds `investment_optimiser.db` and `portfolio_latest.csv` (saved next to the database).

**Python to sort out (2026-12-01; on either PC; delete this paragraph when done):** neither PC has its own Python any more; everything runs on uv's Python (`C:\workbench\ops\PROJECTS-ACROSS-PCS.md` section 8, "Python tidy-up"). This project has no `.python-version`, so uv picks a Python itself and the two PCs can differ. In this folder: `uv python pin 3.14` (writes `.python-version`), `uv sync`, `uv run pytest`. Before `uv sync`, look at each `.venv` here: if the `home =` line in its `.venv\pyvenv.cfg` points anywhere other than uv's own Pythons (`…\uv\python\…`), it was built on a PC Python that has since been removed: delete that `.venv` folder (git ignores it; `uv sync` rebuilds it). Don't wait for an error: uv doesn't always give one (2026-12-01 it stopped with "Could not find a suitable Python executable"; 2026-12-02, in a project pinned to another version, it said "Checked" and left the `.venv` broken). If the tests pass, commit `.python-version` (and `uv.lock` if it changed) and push; if not, note here what failed.

**Failing test (found 2026-12-01, not yet looked at):** `tests/test_app_smoke.py::test_app_uploads_csv_and_immediately_updates_authoritative_snapshot` times out at its 10-second limit every run on the desktop (Python 3.13 and 3.14 alike), not just once on a busy PC. Decide whether the limit or the app is the problem; delete this paragraph when fixed.

**Notes from the data move (2026-11-30).** Nothing here is outstanding; it's how the data works since the move.
- `src/investment_optimiser/data_dir.py` works out the location from `WORKBENCH_DATA` and stops with a clear message if it's missing. `INVESTMENT_OPTIMISER_DB_URL` still overrides it (tests and one-offs). `.streamlit/secrets.toml` no longer sets a location.
- The database uses **rollback mode (`journal_mode = DELETE`), not WAL**, set in `db.py` and `refresh.py`; `refresh.py` uses SQLite's default `synchronous = FULL`. Don't switch WAL back on: see the database rules in the ops doc. Converted 2026-11-30: 16 tables, 6,740 rows, integrity ok.
- On the laptop, the repo's `data\` folder and the stray root `investment_optimiser.db` / `test_tmp.db` are leftovers from before the move and are no longer used. A pre-move safety copy (with the old WAL files) is in `tmp\pre-drive-move-2026-11-30\`.
- Tests: 496 passed on 2026-11-30 (the Streamlit smoke tests have a 10-second limit and can time out once on a busy PC; rerun).

## Purpose
This repository builds a local decision-support tool for UK SIPP portfolio allocation.
It is recommendation-only, not trade automation.

The stable product and architecture source of truth is `docs/system-design.md`.

## Default Workflow
When a task starts from a GitHub issue, use the repo's `$implement` workflow by default instead of jumping straight to edits.

For issue-driven work:
- resolve the repository from `git remote get-url origin`
- read the issue with `gh issue view <number> --json number,title,body,comments`
- follow the `$implement` phases before editing, including loading any lessons in `docs/solutions/` when present, scanning the codebase, doing external research, producing a plan, and waiting for approval before implementation

## Design Guardrails
Keep changes aligned with `docs/system-design.md`.

Do not collapse the product into a gilt-only tool.

Preserve the distinction between current holdings as implementation state and the strategic baseline as decision truth.

Preserve explainability, auditability, and replayability as first-class requirements.

## Commands
Run the app:
`uv run streamlit run app.py`

Run tests:
`uv run pytest`
