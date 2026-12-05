"""Keep pytest's SQLite state separate from the live Compose data volume."""
import os
from pathlib import Path
from tempfile import gettempdir
from uuid import uuid4

TEST_DATABASE = Path(gettempdir()) / f"bioresearch-agent-pytest-{uuid4().hex}.sqlite"
os.environ["BIORESEARCH_DATABASE_URL"] = f"sqlite:///{TEST_DATABASE.as_posix()}"


def pytest_sessionfinish(session, exitstatus):
    from bioresearch_agent.database.models import engine

    engine.dispose()
    for path in (TEST_DATABASE, Path(f"{TEST_DATABASE}-wal"), Path(f"{TEST_DATABASE}-shm")):
        path.unlink(missing_ok=True)
