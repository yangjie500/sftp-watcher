import runpy
import sqlite3
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import pytest


@pytest.mark.parametrize("invalid_module", [None, "boto3", "botocore"])
def test_packaged_imports_include_s3_sdk_and_reject_external_modules(
    tmp_path: Path, invalid_module: str | None
) -> None:
    script = Path(__file__).resolve().parents[1] / "tools/windows_bundle_smoke.py"
    check_imports = runpy.run_path(str(script))["check_packaged_imports"]
    packages = tmp_path / "app/Lib/site-packages"

    def import_module(name: str) -> SimpleNamespace:
        root = tmp_path / "outside" if name == invalid_module else packages
        return SimpleNamespace(__file__=str(root / name / "__init__.py"))

    with patch("importlib.import_module", side_effect=import_module) as importer:
        if invalid_module is not None:
            with pytest.raises(RuntimeError, match=f"site-packages: {invalid_module}"):
                check_imports(packages)
        else:
            check_imports(packages)
            names = {call.args[0] for call in importer.call_args_list}
            assert {"boto3", "botocore", "s3transfer", "jmespath"} <= names


def test_packaged_imports_fail_when_s3_sdk_is_missing(tmp_path: Path) -> None:
    script = Path(__file__).resolve().parents[1] / "tools/windows_bundle_smoke.py"
    check_imports = runpy.run_path(str(script))["check_packaged_imports"]

    def import_module(name: str) -> SimpleNamespace:
        if name == "boto3":
            raise ModuleNotFoundError("boto3")
        return SimpleNamespace(__file__=str(tmp_path / name / "__init__.py"))

    with patch("importlib.import_module", side_effect=import_module):
        with pytest.raises(ModuleNotFoundError, match="boto3"):
            check_imports(tmp_path)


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
