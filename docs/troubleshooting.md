# 3. Troubleshooting

This guide covers common deployment and runtime failures. See
[Configuration](configuration.md) for environment variables and
[Operations](operations.md) for routine database administration.

## Start With the Logs

For a local installation, run from the project directory:

```bash
uv run --no-sync sftp-watcher --version
uv run --no-sync sftp-watcher --env-file .env
```

For Helm, these examples assume release `watcher`, namespace `sftp-watcher`,
and no resource name overrides:

```bash
kubectl get pods,pvc -n sftp-watcher
kubectl describe deployment watcher-sftp-watcher -n sftp-watcher
kubectl logs deployment/watcher-sftp-watcher -n sftp-watcher -c db-migrate
kubectl logs deployment/watcher-sftp-watcher -n sftp-watcher -c sftp-watcher --tail=200
```

If a pod is pending or repeatedly restarting, use `kubectl describe pod <pod-name>
-n sftp-watcher` and inspect events. Use `kubectl logs <pod-name>
-n sftp-watcher -c sftp-watcher --previous` for its previous container logs.
The migration container exists only when migrations are enabled.

A running process or pod does not prove that files are being published. Look for
`Published bundle content to Git` and check the remote branch. The application
can log a poll failure and continue running.

Before sharing diagnostics, redact passwords, authorization headers, tokens,
and credential-bearing URLs. Do not paste your entire environment or Secret.

## Local Startup and Configuration

| Error or symptom | Likely cause | Resolution |
| --- | --- | --- |
| `sftp-watcher` or `sftp-watcher-db: command not found` | The project is not installed in the active environment. | Run `uv sync --locked --no-dev`, then use `uv run --no-sync sftp-watcher` or `uv run --no-sync sftp-watcher-db`. |
| Required configuration is missing | Missing environment variables, wrong working directory, or wrong environment file. | Compare with [Configuration](configuration.md); pass `--env-file` to the watcher when not using the default `.env`. |
| Editing `.env` has no effect | An existing process environment value overrides the file, or the running application has not restarted. | Check the specific variable without exposing secrets, remove the unwanted override, then restart the watcher. |
| Tenant mapping fails validation | `GIT_TENANT_REMOTE_URLS_JSON` is not a JSON object with nonempty string keys and values. | Use a value such as `{"mario":"https://gitlab.example.com/team/mario.git"}`. In `.env`, single-quote the complete JSON value. |
| Local log file is not created or permission is denied | Log path is unset or the process cannot write there. | Set `SFTP_WATCHER_LOG_FILE` to a writable path outside the downloads directory. The current file handler does not rotate logs. |

## SFTP Connection and File Discovery

| Error or symptom | Checks and resolution |
| --- | --- |
| Connection refused, timeout, or DNS error | Check `SFTP_HOST`, `SFTP_PORT`, server availability, firewall rules, and connectivity from the actual container or pod network. A successful connection from your laptop is not sufficient. |
| Authentication failed | Verify `SFTP_USERNAME`, the selected credential source, and password. The current application passes username/password to the client; setting `SFTP_PRIVATE_KEY_PATH` does not enable key authentication. |
| Remote directory is missing or access is denied | Check `SFTP_REMOTE_DIR` against the account's visible SFTP root and confirm read/list permissions. |
| File is not discovered | Check directory depth, `SFTP_MAX_DEPTH`, and `SFTP_EXCLUDE_DIRS`. Also inspect the state database: an existing file identity is not treated as new. |
| Download fails with permission denied or no space left | Check the downloads mount, free space, and permissions for the application user. Check temporary storage as well when extraction or Git cloning fails. |

File identity uses remote path, size, and modification time. Re-uploading a file
with the same identity does not automatically retry a failed processing record.
See [Retry a Failed Record](#retry-a-failed-record) below.

## Bundle Processing

| Error or symptom | Cause and resolution |
| --- | --- |
| `Filename provides fewer metadata values than requested` | The filename must supply tenant, project, and version in that order. Match `BUNDLE_FILENAME_METADATA_SEPARATOR` to the producer, for example `mario-+frontend-+22.0.7.tar.gz.bundle` with separator `-+`. |
| `Filename contains empty metadata value` | One of the required filename fields is empty. Correct the upstream filename. |
| `Could not find nested tarball next to signature file` | A signature exists, so discovery uses its directory. Place the nested archive beside the signature; the unsigned fallback does not apply in this case. |
| `Could not find nested tarball in unsigned outer bundle` | No signature and no supported nested archive were found. Supply the expected outer/inner archive structure. |
| `Found multiple nested tarball candidates` | Discovery cannot choose one archive. For signed bundles, leave exactly one candidate across the signature directories; for unsigned bundles, leave exactly one supported nested archive in the outer bundle. |
| `Unsafe path detected in tarball` or extraction filter rejects a member | The archive contains an unsafe path or member. Fix the producer's archive; do not disable extraction protection. |
| Archive cannot be opened or is truncated | Check that the upload completed and the content is a valid archive, not just a file with a tar suffix. Repair the upstream bundle before retrying. |
| `Failed to extract tarball metadata; continuing` | Optional telemetry metadata could not be read. Git processing continues, but later steps may still fail independently. |

Optional `TIMESTAMP.json` must be at the outer archive root, with values such as:

```json
{"TIMEDATE": "20241028T115959", "SIZEOFFILE": "12323 KB"}
```

Use `TIMEDATE`, not `TIMESTAMP`, as the key. The size parser expects the `KB`
unit. These optional fields are separate from the required filename metadata.
See [Bundle Format](bundle-format.md) for the complete expected layout.

## Git Publishing

| Error or symptom | Cause and resolution |
| --- | --- |
| `No Git remote URL configured for tenant_id=...` | Add the filename's tenant to `GIT_TENANT_REMOTE_URLS_JSON`, or configure an intentional `GIT_REMOTE_URL` fallback. Check the separator and tenant spelling before adding a mapping. |
| Invalid branch name or missing template field | Check `GIT_BRANCH_TEMPLATE` and the filename values. For a release pipeline expecting slashes, use `release/{tenant_id}/{project_name}/{project_version}`. |
| Remote branch not found during clone | `GIT_BASE_BRANCH` must exist in the selected repository. Initialize an empty repository with that branch or select an existing branch. |
| Authentication failed, HTTP 401/403, or prompts disabled | Verify `GIT_USERNAME`, `GIT_PASSWORD`, repository access, and token permissions. Git runs noninteractively; it cannot wait for a password prompt. Check protected-branch rules for push failures. |
| Self-signed certificate or unable to get local issuer certificate | Configure Git to trust the server's CA, mounting the CA in the container if needed. `SFTP_WATCHER_TELEMETRY_VERIFY_TLS` affects telemetry only, not Git. Prefer installing trust over disabling verification. |
| `Git command timed out` | The operation exceeded `GIT_TIMEOUT_SECONDS`. Check DNS, egress, proxy settings, credentials, and repository size. Increase the timeout only after confirming access works. A timeout may occur before Git produces a useful error. |
| Push rejected or non-fast-forward | Check the Git error, branch permissions, and concurrent writers. Inspect the remote branch before retrying; do not force-push as a generic fix. |
| Push succeeds but no GitLab pipeline starts | Check the generated branch against GitLab workflow/rules and confirm `.gitlab-ci.yml` exists on that branch. The watcher publishes files; GitLab decides whether to start a pipeline. |

See [Git Publishing](git-publishing.md) for target resolution and publishing
behavior. Diagnose access from the same runtime environment and identity as
the watcher, without embedding passwords in diagnostic command lines.

## SQLite State and Migrations

| Error or symptom | Checks and resolution |
| --- | --- |
| Missing table or schema mismatch | Run the migrations shipped with the application against its actual state directory. For Helm, inspect the `db-migrate` init-container logs. |
| `unable to open database file` or read-only database | Verify `SFTP_STATE_STORE_DIR`, the mounted state PVC, and directory write permissions. SQLite also needs to create journal/WAL files alongside the database. |
| `database is locked` | Check for multiple watcher instances, manual writers, and storage locking behavior. Stop conflicting writers; do not delete the database or WAL files to clear the error. |
| Admin CLI shows no expected records | Ensure `--db-dir` points to the same directory/mount used by the watcher, not another local database. The CLI opens SQLite directly, not through a service endpoint. |

For local migration, from the project root with the correct configuration:

```bash
uv run --no-sync alembic upgrade head
uv run --no-sync alembic current
```

Alembic loads the default `.env`; the watcher's `--env-file` option does not
configure Alembic. Export the correct `SFTP_STATE_STORE_DIR` when using another
environment file. Back up the database before migration or manual repair.

### Retry a Failed Record

Processing errors mark the record `failed`. Only pending records are selected
for processing, so fixing credentials or restarting alone does not retry it.

1. Fix the original error and check whether Git already received the content.
2. List failed records using the watcher's actual state directory:

   ```bash
   uv run --no-sync sftp-watcher-db list --db-dir ./data/state --state failed
   ```

3. Confirm the record's `local_path` still exists. Marking pending does not
   re-download the file; restore a missing local bundle before retrying.
4. Use the exact identity from the listing (the following values are examples):

   ```bash
   uv run --no-sync sftp-watcher-db mark-pending \
     --db-dir ./data/state \
     --remote-path upload/mario-+frontend-+22.0.7.tar.gz.bundle \
     --size 123456 \
     --mtime 1720000000
   ```

The next processing cycle can retry it. Coordinate manual state changes with
the watcher and avoid replaying records blindly: external Git work may already
have completed before a later failure.

## Helm and Persistent Storage

| Error or symptom | Checks and resolution |
| --- | --- |
| Pod pending with PVC not found | `persistence.downloadedFiles.existingClaim` and `persistence.stateStore.existingClaim` take **PVC names, not PV names**, in the release namespace. Existing claims are not created by the chart. |
| PVC remains pending | Inspect `kubectl describe pvc <claim> -n sftp-watcher` for storage class, capacity, access mode, or provisioning errors. |
| Enabling persistence creates no PVC | A nonempty `existingClaim` tells the chart to reuse a claim. Clear it for chart-managed creation, then configure storage class and size. |
| Init container fails | Inspect `db-migrate` logs and verify configuration, Secret references, state volume permissions, and schema compatibility. The watcher waits for this container to succeed. |
| `ImagePullBackOff` | Check image repository/tag, registry access, and image pull credentials. Confirm the container publishing job succeeded, not just the release job. |
| Route resource is unsupported | OpenShift Routes are not available on ordinary Kubernetes clusters. Disable `databaseAdmin.route.enabled` there. |
| VS Code flags `{{ ... }}` as invalid YAML | Helm templates are not plain YAML before rendering. Use Helm-aware editor support and validate with `helm lint` and `helm template`, not by removing template expressions. |

See [Deployment](deployment.md) for complete Helm values and validation commands.

## Telemetry and Local Retention

| Error or symptom | Checks and resolution |
| --- | --- |
| Collector connection/export failures | Verify endpoint, network access, and collector receiver configuration. The application uses OTLP HTTP/protobuf; setting `OTEL_EXPORTER_OTLP_PROTOCOL` does not switch it to gRPC. |
| Telemetry HTTP 401/403 | Check backend token scope and `OTEL_EXPORTER_OTLP_HEADERS`, without exposing the token in logs or tickets. |
| Telemetry certificate verification fails | Configure trusted CA certificates and mount them in the runtime. Disabling verification with `SFTP_WATCHER_TELEMETRY_VERIFY_TLS=false` removes server identity verification and should not be the production fix. |
| Collector is intentionally unavailable | Set `SFTP_WATCHER_TELEMETRY_ENABLED=false` and restart. Local logging remains available. |
| Local downloads disappear | Cleanup deletes old files by modification time, independently of processing state. Review `CLEANUP_LOCAL_FILES_ENABLED` and `LOCAL_FILE_RETENTION_DAYS`; keep the state database and logs outside the download tree. |

See [Observability](observability.md) for collector setup and verification.
For image build errors, dependency compilation failures, or missing published
tags, see [Container CI/CD](container-ci.md).
