# 4. Windows Air-Gapped Bundle

This guide covers the **current SFTP-to-Git application**, packaged with embedded
Python, MinGit, dependencies, migrations, and batch launchers. The destination
does not need a separate Python, pip, uv, or Git installation when using the
provided launcher.

The packaging originated on `ci/build-app-on-windows`, but that historical branch
contains the older AAP application. Do not select it to build the current
Git-publishing release. AAP credentials are not used by the current bundle.

## Implementation and Validation Status

| File | Responsibility |
| --- | --- |
| [Windows workflow](../.github/workflows/windows-airgap-bundle.yml) | Manual Windows build and artifact upload. |
| [Build script](../tools/build_windows_airgap.ps1) | Verified downloads, dependency packaging, launchers, checks, and ZIP creation. |
| [Smoke checks](../tools/windows_bundle_smoke.py) | Packaged imports, migrations, admin CLI, launcher failure handling, and local Git publishing. |

The Linux-side Git smoke test and targeted tests have passed. At the time this
guide was updated, the complete Windows workflow had **not yet been run**.
Run it successfully and validate on your intended Windows Server version before
approving deployment. A Windows Server 2022 build runner does not guarantee
compatibility with every Windows Server version.

## Run the Build on Demand

**Windows Airgap Bundle** has only a `workflow_dispatch` trigger. It is independent
of `ci.yml`: pushes, PRs, and release tags do not automatically run it. Ordinary
CI success does not imply a Windows bundle was built.

Commit the workflow, both scripts, and intended application changes. Merge the
workflow into the default branch (`main`) so GitHub displays **Run workflow**.

1. Open the repository's **Actions** tab.
2. Select **Windows Airgap Bundle**.
3. Click **Run workflow** and select a branch containing the packaging files.
4. Wait for **Build and verify Windows bundle** to succeed.
5. Review the source commit and checksum in the run summary.

Alternatively, with an authenticated GitHub CLI and workflow permissions:

```bash
gh workflow run windows-airgap-bundle.yml --ref main
gh run list --workflow windows-airgap-bundle.yml --limit 5
gh run watch <run-id>
```

Replace `main` with the intended branch or tag. That ref must contain the workflow
and both scripts. The selected ref, not necessarily the latest `main`, determines
which application code is packaged.

## Build Contents and Checks

| Setting | Current implementation |
| --- | --- |
| Runner | `windows-2022`, PowerShell, 30-minute timeout. |
| Permissions | Contents read-only; checkout credentials are not persisted. |
| Python | AMD64 CPython `3.11.9` for both build and embedded runtime; exact version and architecture must match. |
| uv | Workflow pins `0.11.24`. |
| Git | Standard AMD64 MinGit `2.56.1.2`, retaining supporting files and licenses. |
| Runtime dependencies | Exported from `uv.lock` with `--locked`, excluding development groups and the project. Binary wheels are hash-checked and installed from the local wheelhouse without index access. |
| Application | Wheel built from the selected source with full Git history for versioning, then installed without dependency re-resolution. |
| Download integrity | Python and MinGit archives must match their pinned SHA-256 checksums before extraction. |
| Artifact | `sftp-watcher-windows-airgap-<run-id>-<run-attempt>`, retained for 14 days. |

Build-backend and build-tool dependencies are separate from the runtime lock;
this is not a guarantee of bit-for-bit reproducible builds. The build needs
internet access for source, tools, archives, and wheels. The destination does not
need package-index access.

Before upload, the build checks:

- Embedded Python version and application version/imports from bundled packages.
- S3 SDK imports (`boto3`, `botocore`, `s3transfer`, and `jmespath`) from bundled
  site-packages, without contacting S3 or resolving credentials.
- Bundled Git resolution/version and local commit/push operations.
- Migration through `migrate-db.bat`, including running it twice.
- Database listing through `sftp-watcher-db.bat` and the schema revision record.
- Watcher launcher rejection of a state path that causes migration to fail.
- The application's Git handler publishing a chart and manifest to a local bare
  repository, preserving `.gitlab-ci.yml`, and skipping an identical second publish.

These tests use temporary state and local repositories. They do not contact your
SFTP or S3 server, validate GitLab credentials/TLS, run a GitLab pipeline, or install a
Windows service. They do not replace the normal CI test suite.

## Download and Verify

Download the artifact from the successful run. It contains:

```text
sftp-watcher-windows-airgap.zip
sftp-watcher-windows-airgap.zip.sha256
```

The browser download may wrap these files in another ZIP; extract that wrapper
first. This is a workflow artifact, not a container image or automatically
attached release asset. Retain approved artifacts outside GitHub before expiry.

Transfer both files through your approved process. From their directory on
Windows, verify the application ZIP before extraction:

```powershell
$archive = ".\sftp-watcher-windows-airgap.zip"
$expected = ((Get-Content "$archive.sha256" -Raw).Trim() -split '\s+')[0]
$actual = (Get-FileHash $archive -Algorithm SHA256).Hash
if ($actual -ne $expected) { throw "Bundle checksum mismatch" }
Expand-Archive -Path $archive -DestinationPath C:\sftp-watcher
```

Use a new/empty destination. Also compare against the trusted workflow summary:
a checksum transported alongside a ZIP is not a digital signature.

## Bundle Layout

```text
C:\sftp-watcher\
  python\                         Embedded Python and ._pth configuration
  git\cmd\git.exe                MinGit; retain the entire git directory
  app\Lib\site-packages\          Application and runtime dependencies
  wheelhouse\                     Dependency and application wheels
  requirements.txt                Locked dependency export with hashes
  alembic\                        Migration scripts
  alembic.ini
  migrate-db.bat
  run-sftp-watcher.bat
  sftp-watcher-db.bat
  windows_bundle_smoke.py
  .env                            Create on the server; not supplied by the build
```

Downloaded Python and MinGit archives are removed after extraction. Keep the
remaining structure intact. The watcher launcher prepends `git\cmd` to its own
`PATH`, not the machine-wide `PATH`. Direct Python invocation requires configuring
Git's `PATH` yourself.

## Configure the Server

Create `.env` beside `run-sftp-watcher.bat`, not inside `python` or `app`:

```powershell
Set-Location C:\sftp-watcher
New-Item -ItemType File -Path .env
notepad .env
```

Example for password-based SFTP and HTTPS Git authentication:

```dotenv
SFTP_HOST=sftp.example.internal
SFTP_PORT=22
SFTP_USERNAME=watcher
SFTP_PASSWORD=replace-me
SFTP_CREDENTIAL_SOURCE=config
SFTP_REMOTE_DIR=upload
SFTP_LOCAL_DIR=C:/sftp-watcher-data/downloads
SFTP_STATE_STORE_DIR=C:/sftp-watcher-data/state
SFTP_WATCHER_LOG_FILE=C:/sftp-watcher-data/logs/watcher.log
SFTP_WATCHER_TELEMETRY_ENABLED=false

GIT_TENANT_REMOTE_URLS_JSON='{"mario":"https://gitlab.example.internal/team/mario.git"}'
GIT_BRANCH=main
GIT_BRANCH_TEMPLATE=release/{tenant_id}/{project_name}/{project_version}
GIT_USERNAME=watcher
GIT_PASSWORD=replace-with-git-token
GIT_AUTHOR_NAME=SFTP Watcher
GIT_AUTHOR_EMAIL=watcher@example.internal
GIT_TIMEOUT_SECONDS=120
BUNDLE_FILENAME_METADATA_SEPARATOR=-+
```

Replace placeholders and match the tenant mapping to incoming filenames. The
repository must contain the base branch, and credentials must allow clone and
push to the generated release branch. See [Configuration](configuration.md)
and [Bundle Format](bundle-format.md).

Use absolute data paths and grant the runtime account write access. Keep state
and logs outside the download tree because download cleanup is recursive.
Restrict `.env` access; never commit it or embed production credentials in the
build. Existing process environment variables override `.env` values.

The server still needs internal SFTP/GitLab connectivity, plus CyberArk or
telemetry connectivity if enabled. Configure trusted CAs for private HTTPS
services. Telemetry TLS settings do not control Git's certificate checks.

### Optional S3 Archive

Build a new ZIP from the S3-enabled source and updated lockfile. The build script
already exports production dependencies from `uv.lock`, so it includes Boto3 and
its dependencies without installing an AWS CLI or development typing stubs.
Existing ZIPs do not acquire the SDK when configuration is changed.

Add these settings to the bundle-root `.env`, or supply them to the runtime account
through its environment:

```dotenv
S3_ARCHIVE_ENABLED=true
S3_ARCHIVE_ENDPOINT_URL=https://s3.example.internal
S3_ARCHIVE_BUCKET=bundle-archive
S3_ARCHIVE_PREFIX=incoming
S3_ARCHIVE_REGION=us-east-1
S3_ARCHIVE_ADDRESSING_STYLE=path
S3_ARCHIVE_CA_BUNDLE_PATH=C:/sftp-watcher/certs/internal-ca.pem
AWS_ACCESS_KEY_ID=replace-with-access-key
AWS_SECRET_ACCESS_KEY=replace-with-secret-key
# AWS_SESSION_TOKEN=replace-with-session-token
```

Confirm the region with your storage administrator. Place the PEM CA bundle at
`C:\sftp-watcher\certs\internal-ca.pem`, readable by the runtime account. Omit the
CA setting if the service is already trusted by the SDK. This certificate is
deployment-specific and is not included in the build. HTTPS verification remains
enabled; telemetry/Git TLS settings do not change S3 verification.

Keep credentials out of the ZIP, source control, and build logs. Omit AWS variables
when using another SDK credential provider. Restart the watcher after changing
configuration or credentials. An air-gapped server still needs network access to
the internal S3 endpoint when this feature is enabled.

Check the packaged SDK without contacting S3:

```powershell
.\python\python.exe -c "import boto3, botocore, s3transfer; print(boto3.__version__)"
```

Validate an actual SFTP bundle after startup: confirm the original object is in
the bucket before Git publishing. Upload failures stop processing that file and
leave it failed, not automatically retried. See
[S3 deployment and verification](deployment.md#optional-s3-archiving).

## Migrate, Start, and Verify

From the extracted bundle directory:

```powershell
.\python\python.exe --version
.\git\cmd\git.exe --version
.\python\python.exe -m sftp_watcher --version
.\migrate-db.bat
if ($LASTEXITCODE -ne 0) { throw "Database migration failed" }
.\python\python.exe -m alembic -c .\alembic.ini current
if ($LASTEXITCODE -ne 0) { throw "Cannot inspect database revision" }
.\run-sftp-watcher.bat
```

The watcher launcher runs migration itself, so the explicit migration above is
optional and useful for diagnosis. It stops if migration fails or bundled Git
is missing. Launchers return nonzero exit codes when their commands fail.
Migration and watcher startup both use the bundle directory for configuration.

The process runs in the foreground; Ctrl+C stops it. No service or scheduled task
is installed. Arrange supervision separately for unattended use. Run one watcher
against a state database and validate a real representative bundle: inspect logs,
the generated Git branch/content, and any expected GitLab pipeline.

Inspect the same state directory with:

```powershell
.\sftp-watcher-db.bat list --db-dir C:\sftp-watcher-data\state
.\sftp-watcher-db.bat list --db-dir C:\sftp-watcher-data\state --state failed
```

The CLI opens SQLite directly. See
[Troubleshooting](troubleshooting.md#retry-a-failed-record) before retrying failed
records; fixing configuration alone does not reset their state.

## Upgrades and Runtime Maintenance

1. Record the approved source commit, application version, and bundle checksum.
2. Stop the watcher and back up its state directory and configuration.
3. Extract the verified new bundle to a separate directory. Preserve external
   data and securely provision the existing `.env` for the new application.
4. Review and run migrations against the intended database.
5. Start and verify the new version before removing the previous application.

Rolling back code after migration may require restoring a compatible database
backup; an older executable may not understand a newer schema.

The pins, especially Python `3.11.9`, are not a statement of production approval
or absence of vulnerabilities. Scan and approve the complete bundle. Maintain
Python's `PythonVersion` and `PythonSha256` in the script together with workflow
`PYTHON_VERSION`. Update `GitVersion` and `GitSha256` together from a reviewed
upstream release. Update workflow `UV_VERSION` when changing tooling. Review
`pyproject.toml` and `uv.lock` together when changing application dependencies.

## Build Locally on Windows

Use a connected Windows machine with PowerShell, Git for source checkout/versioning,
uv, and AMD64 CPython **3.11.9** with pip. From the repository root:

```powershell
python --version
uv --version
.\tools\build_windows_airgap.ps1 -PythonVersion 3.11.9
```

The script recreates `dist/windows-airgap`, runs the same smoke checks, and writes
`dist/sftp-watcher-windows-airgap.zip`. The adjacent `.sha256` file and GitHub
summary are generated by the workflow, not the script. For a local build,
compute and securely record `Get-FileHash -Algorithm SHA256` for the ZIP yourself.

Changing `-PythonVersion` does not install build Python; it must already match
exactly, and the matching `-PythonSha256` must also be supplied. A changed
`-GitVersion` similarly requires its matching `-GitSha256`. Never bypass a hash
failure. Keep deployment state and secrets out of the disposable build directory.

## Common Problems

| Symptom | Checks and resolution |
| --- | --- |
| No Run workflow button | Merge the workflow into the default branch, check Actions permissions, and select Windows Airgap Bundle rather than CI. |
| No artifact after failure | Upload occurs only after build and smoke checks succeed. Diagnose the failed step; do not deploy a partial bundle. |
| Python mismatch | Install the exact AMD64 CPython version requested; a different patch version also fails validation. |
| SHA-256 mismatch | Stop and check the version/hash pair against the trusted distribution. Do not blindly accept the new download's hash. |
| Lock export or wheel download fails | Check `pyproject.toml`/`uv.lock` consistency and Windows AMD64 wheel availability. Update dependencies deliberately, not during deployment. |
| Imports fail | Extract the complete ZIP and preserve `python*._pth` and the adjacent site-packages layout. |
| Migration fails | Check `.env`, inherited overrides, state path permissions, and migration logs. The watcher is intentionally not started. |
| Git missing or wrong executable | Use the batch launcher and retain the full `git` directory. Direct Python invocation does not get the launcher's `PATH`. |
| Git authentication/TLS fails | Verify credentials, repository permissions, network access, and CA trust from the runtime account. Local smoke checks cannot validate these. |
| Startup requests AAP settings | Check the source ref and artifact: this indicates an older application, not the current Git-publishing bundle. |
| Closing the terminal stops the application | The launcher is a foreground process, not a Windows service. Configure appropriate supervision. |
