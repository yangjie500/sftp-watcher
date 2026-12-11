"""Offline smoke checks, run with the interpreter packaged in the Windows bundle."""

import argparse
import importlib
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from sftp_watcher.bundle.models import PreparedBundleRequest
from sftp_watcher.config import GitPublisherConfig
from sftp_watcher.handler.git_command_runner import GitCommandRunner
from sftp_watcher.handler.git_prepared_bundle_handler import GitPreparedBundleHandler
from sftp_watcher.handler.git_publish_target import (
    MappingGitPublishTargetResolver,
    TemplateGitPublishBranchResolver,
)


def check(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def run(args: list[str], cwd: Path) -> str:
    completed = subprocess.run(
        args, cwd=cwd, capture_output=True, text=True, timeout=60, check=False
    )
    check(
        completed.returncode == 0,
        f"Command failed: {args!r}\n{completed.stdout}\n{completed.stderr}",
    )
    return completed.stdout


def check_git_publish(root: Path) -> None:
    runner = GitCommandRunner()
    remote = root / "remote.git"
    seed = root / "seed"
    source = root / "source"
    source.mkdir()
    runner.run(("init", "--bare", str(remote)))
    runner.run(("init", "--initial-branch=main", str(seed)))
    runner.run(("config", "user.name", "Bundle Test"), cwd=seed)
    runner.run(("config", "user.email", "bundle-test@example.invalid"), cwd=seed)
    pipeline = "stages: [test]\n"
    (seed / ".gitlab-ci.yml").write_text(pipeline, encoding="utf-8")
    runner.run(("add", "."), cwd=seed)
    runner.run(("commit", "-m", "Seed main"), cwd=seed)
    runner.run(("push", str(remote), "main"), cwd=seed)

    chart = source / "charts" / "app"
    chart.mkdir(parents=True)
    chart_text = "apiVersion: v2\nname: app\nversion: 1.0.0\n"
    (chart / "Chart.yaml").write_text(chart_text, encoding="utf-8")
    (source / "release.json").write_text('{"tenant_id":"smoke"}\n', encoding="utf-8")
    handler = GitPreparedBundleHandler(
        config=GitPublisherConfig(),
        publish_target_resolver=MappingGitPublishTargetResolver(
            tenant_remote_urls={"smoke": str(remote)}, default_branch="main"
        ),
        publish_branch_resolver=TemplateGitPublishBranchResolver(
            branch_template="release/{tenant_id}/{project_name}/{project_version}"
        ),
        git_runner=runner,
    )
    request = PreparedBundleRequest(
        source_dir=source,
        tenant_id="smoke",
        project_name="app",
        project_version="1.0.0",
        remote_tarball_path="upload/smoke-+app-+1.0.0.tar.gz.bundle",
        bundle_name="smoke-+app-+1.0.0.tar.gz.bundle",
    )
    result = handler.handle(request)
    branch = "release/smoke/app/1.0.0"
    check(
        result.handled and result.branch == branch, "Publish did not create the branch"
    )
    commit = runner.run((f"--git-dir={remote}", "rev-parse", branch)).stdout.strip()
    check(commit == result.commit_sha, "Remote commit does not match publish result")
    for name, expected in (
        (".gitlab-ci.yml", pipeline),
        ("charts/app/Chart.yaml", chart_text),
        ("release.json", '{"tenant_id":"smoke"}\n'),
    ):
        actual = runner.run((f"--git-dir={remote}", "show", f"{branch}:{name}")).stdout
        check(actual == expected, f"Unexpected published content: {name}")
    check(not handler.handle(request).handled, "Identical publish should be a no-op")
    print("Application Git publishing smoke test passed")


def check_database_revision(database: Path) -> None:
    # SQLite's connection context manager ends transactions but does not close it.
    # Windows cannot remove the temporary database until the handle is closed.
    with closing(sqlite3.connect(database)) as connection:
        check(
            connection.execute("SELECT version_num FROM alembic_version").fetchone()
            is not None,
            "Migration did not record a schema version",
        )


def check_packaged_imports(site_packages: Path) -> None:
    for name in (
        "sftp_watcher.app",
        "paramiko",
        "sqlalchemy",
        "alembic",
        "cryptography",
        "boto3",
        "botocore",
        "s3transfer",
        "jmespath",
    ):
        module = importlib.import_module(name)
        check(
            module.__file__ is not None
            and Path(module.__file__).resolve().is_relative_to(site_packages),
            f"Import did not come from bundled site-packages: {name}",
        )


def check_windows_bundle(bundle: Path, root: Path, expected_python: str) -> None:
    check(os.name == "nt", "Full bundle checks require Windows")
    check(
        platform.python_version() == expected_python, "Embedded Python version mismatch"
    )
    check(
        Path(sys.executable).resolve() == (bundle / "python/python.exe").resolve(),
        "Smoke test must use bundled Python",
    )
    git = shutil.which("git")
    check(
        git is not None
        and Path(git).resolve() == (bundle / "git/cmd/git.exe").resolve(),
        "Application is not resolving bundled Git",
    )
    site_packages = (bundle / "app/Lib/site-packages").resolve()
    check_packaged_imports(site_packages)
    version = run([sys.executable, "-m", "sftp_watcher", "--version"], bundle)
    check(bool(version.strip()), "Application version output is empty")

    state = root / "state"
    with patch.dict(os.environ, {"SFTP_STATE_STORE_DIR": str(state)}):
        for _ in range(2):
            run(["cmd.exe", "/d", "/c", "migrate-db.bat"], bundle)
        run([sys.executable, "-m", "alembic", "-c", "alembic.ini", "current"], bundle)
        listing = run(
            [
                "cmd.exe",
                "/d",
                "/c",
                "sftp-watcher-db.bat",
                "list",
                "--db-dir",
                str(state),
            ],
            bundle,
        )
        check("process_state" in listing, "Database admin did not list records")
    check_database_revision(state / "download_state.sqlite3")

    # A file cannot be a state directory: migration must fail before watcher startup.
    invalid_state = root / "not-a-directory"
    invalid_state.write_text("block migration", encoding="utf-8")
    with patch.dict(os.environ, {"SFTP_STATE_STORE_DIR": str(invalid_state)}):
        completed = subprocess.run(
            ["cmd.exe", "/d", "/c", "run-sftp-watcher.bat"],
            cwd=bundle,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    check(completed.returncode != 0, "Watcher launcher ignored migration failure")
    check(
        "Database migration failed; watcher was not started." in completed.stderr,
        "Watcher launcher did not report migration failure",
    )
    print("Packaged imports, version, migrations, and batch launchers passed")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--expected-python", default="")
    args = parser.parse_args()
    bundle: Path | None = args.bundle.resolve() if args.bundle else None
    with tempfile.TemporaryDirectory(prefix="watcher smoke ") as temporary:
        root = Path(temporary)
        hooks = root / "empty-hooks"
        hooks.mkdir()
        config = root / "gitconfig"
        config.write_text(
            "[commit]\n\tgpgsign = false\n[core]\n\tautocrlf = false\n"
            f'\thooksPath = "{hooks.as_posix()}"\n',
            encoding="utf-8",
        )
        # Isolate checks from developer credentials, signing, and repository overrides.
        env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith("GIT_")
        }
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=str(config))
        if bundle is not None:
            env["PATH"] = str(bundle / "git/cmd") + os.pathsep + env.get("PATH", "")
        with patch.dict(os.environ, env, clear=True):
            if bundle is not None:
                check_windows_bundle(bundle, root, args.expected_python)
            check_git_publish(root)


if __name__ == "__main__":
    main()
