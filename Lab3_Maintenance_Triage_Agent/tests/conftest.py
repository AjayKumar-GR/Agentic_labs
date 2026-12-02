"""Shared fixtures. Every test gets its OWN fresh, seeded SQLite file in a temp folder,
so tests never touch data/maintenance.db and never need an API key."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from database.seed import seed_database  # noqa: E402


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    monkeypatch.setenv("LAB3_DB_PATH", str(path))   # also inherited by MCP server subprocesses
    seed_database(path)
    return path
