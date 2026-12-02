import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.models import ConnectionParams  # noqa: E402
from database.sample import create_sample_db  # noqa: E402


@pytest.fixture()
def sample_db(tmp_path):
    return create_sample_db(tmp_path / "t.db", overwrite=True)


@pytest.fixture()
def params(sample_db):
    return ConnectionParams(name="test_store", db_type="SQLite", database=str(sample_db))


@pytest.fixture()
def env(tmp_path, monkeypatch):
    """Isolate secrets, generated servers and the registry in a tmp dir."""
    import core.secrets_store as ss
    import mcp_server.generator as gen
    from registry.registry import Registry
    monkeypatch.setattr(ss, "SECRETS_DIR", tmp_path / "secrets")
    monkeypatch.setattr(gen.generate_server, "__defaults__", (tmp_path / "gen",))
    return Registry(tmp_path / "reg.json")
