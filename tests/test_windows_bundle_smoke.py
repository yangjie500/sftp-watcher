import runpy
import sqlite3
import subprocess
import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch


def test_bundle_smoke_publishes_to_local_git() -> None:
    root = Path(__file__).resolve().parents[1]
    completed = subprocess.run(
        [sys.executable, str(root / "tools/windows_bundle_smoke.py")],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "Application Git publishing smoke test passed" in completed.stdout


def test_database_revision_check_closes_connection(tmp_path: Path) -> None:
    _assert_connection_closed(tmp_path, has_revision=True)


def test_database_revision_failure_closes_connection(tmp_path: Path) -> None:
    _assert_connection_closed(tmp_path, has_revision=False)


def _assert_connection_closed(tmp_path: Path, has_revision: bool) -> None:
    script = Path(__file__).resolve().parents[1] / "tools/windows_bundle_smoke.py"
    check_revision = runpy.run_path(str(script))["check_database_revision"]
    database = tmp_path / "state.sqlite3"
    connection = sqlite3.connect(database)
    try:
        connection.execute("CREATE TABLE alembic_version (version_num TEXT)")
        if has_revision:
            connection.execute("INSERT INTO alembic_version VALUES ('test-revision')")
        connection.commit()

        with patch("sqlite3.connect", return_value=connection):
            if has_revision:
                check_revision(database)
            else:
                with TestCase().assertRaisesRegex(
                    RuntimeError, "did not record a schema version"
                ):
                    check_revision(database)

        # Retain the object to ensure closure is explicit, not garbage collection.
        with TestCase().assertRaisesRegex(sqlite3.ProgrammingError, "closed database"):
            connection.execute("SELECT 1")
        database.unlink()
    finally:
        connection.close()
