---
title: "initialize_database closes its own connection — in-memory SQLite unusable in tests"
tags: [testing, sqlite, db, fixtures]
date: 2026-06-03
---

## Problem

A reasonable assumption when writing tests for a new SQLite-backed module is to use
`sqlite3.connect(":memory:")` for speed and isolation. But `initialize_database` in
`src/investment_optimiser/db.py` opens its own connection internally, runs migrations,
then closes it when the `with` block exits. Any subsequent `sqlite3.connect(":memory:")`
call opens a completely different, empty database — the migrated schema is gone.

## Solution

Use `tmp_path` (a real file path) for all tests that need a properly initialised schema.
Call `initialize_database(f"sqlite:///{db_path.as_posix()}")` to migrate it, then open
a fresh `sqlite3.connect(db_path)` to get a connection for the test.

This is the pattern already established in `tests/test_allocation_runs.py` and followed
in `tests/test_read_service.py`. Do not attempt `:memory:` unless you also inline the
migration DDL directly on the connection — which duplicates the migrations and is fragile.
