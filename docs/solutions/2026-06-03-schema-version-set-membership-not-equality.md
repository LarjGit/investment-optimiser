---
title: "Schema version validation must use set membership, not equality"
tags: [allocation-runs, schema, versioning, testing]
date: 2026-06-03
---

## Problem

`validate_allocation_run_snapshot` used `_require_equal(ALLOCATION_RUN_SCHEMA_VERSION, snapshot["schema_version"])` to enforce the schema version. Bumping `ALLOCATION_RUN_SCHEMA_VERSION` from `"v1"` to `"v2"` would cause all existing v1 test fixtures and stored records to fail validation — because the check compares the *current* constant against the *stored* version, not against a set of known valid versions.

## Solution

Replace the equality check with set membership against a `_KNOWN_SCHEMA_VERSIONS` constant:

```python
_KNOWN_SCHEMA_VERSIONS = {"v1", "v2"}

if schema_version not in _KNOWN_SCHEMA_VERSIONS:
    raise ValueError(
        f"snapshot.schema_version must be one of {sorted(_KNOWN_SCHEMA_VERSIONS)}, "
        f"got {schema_version!r}"
    )
```

`ALLOCATION_RUN_SCHEMA_VERSION` remains the version written into *new* snapshots. `_KNOWN_SCHEMA_VERSIONS` is the set of versions accepted on *read*. Adding a new schema version requires updating both constants.
