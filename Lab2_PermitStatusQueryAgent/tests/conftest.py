import pytest

from database.seed import seed


@pytest.fixture
def db_path(tmp_path):
    """A fresh, seeded database in a temp folder - tests never touch data/permits.db."""
    path = tmp_path / "test_permits.db"
    seed(path)
    return path
