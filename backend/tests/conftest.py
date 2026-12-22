"""Shared test setup.

`academy.config` reads the environment once at import, so the data dir must
point somewhere disposable before anything imports `academy`.
"""

import os
import tempfile

os.environ["ACADEMY_DATA_DIR"] = tempfile.mkdtemp(prefix="academy-test-")
os.environ["ACADEMY_SCHEDULER"] = "0"

import pytest  # noqa: E402


@pytest.fixture
def fresh_db():
    """An empty, initialised database for one test."""
    from academy.config import settings
    from academy.db import init_db

    for suffix in ("", "-wal", "-shm"):
        settings.db_path.with_name(settings.db_path.name + suffix).unlink(missing_ok=True)
    init_db()
    yield settings.db_path
