"""Where investment-optimiser's data lives: one answer for the app.

Data is kept out of the repo, on Google Drive, so every PC uses the same files
(the workbench rule: C:\\workbench\\ops\\PROJECTS-ACROSS-PCS.md). Each PC has a Windows
user setting WORKBENCH_DATA = G:\\My Drive\\workbench-data; this project's data is the
investment-optimiser folder inside it, with the database in its data\\ sub-folder.

If the setting is missing this stops with a clear message instead of guessing:
sqlite3 would quietly create a new, empty database in the wrong place.
The INVESTMENT_OPTIMISER_DB_URL setting still overrides everything (tests use it).
"""

from __future__ import annotations

import os
from pathlib import Path


def data_dir() -> Path:
    root = os.environ.get("WORKBENCH_DATA")
    if not root:
        raise RuntimeError(
            "WORKBENCH_DATA isn't set on this PC, so investment-optimiser can't find its data.\n"
            "Set it once (Windows user environment variable) to G:\\My Drive\\workbench-data,\n"
            "then open a new terminal. See C:\\workbench\\ops\\PROJECTS-ACROSS-PCS.md."
        )
    folder = Path(root) / "investment-optimiser"
    if not folder.is_dir():
        raise RuntimeError(
            f"investment-optimiser's data folder wasn't found: {folder}\n"
            "Is Google Drive running, and is WORKBENCH_DATA right?"
        )
    return folder


def default_database_url() -> str:
    return "sqlite:///" + (data_dir() / "data" / "investment_optimiser.db").as_posix()
