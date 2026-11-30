# Configuration Reference

This page documents settings used by the current SFTP-to-Git application.
For installation steps, see [Deployment](deployment.md).

`Required` means the value must be set for that feature or authentication mode.
Values marked as secrets should be supplied through a secret manager, Kubernetes
Secret, or local `.env` file that is not committed.

## How Configuration Is Loaded

The CLI reads `.env` from the working directory by default. Select another file
with `sftp-watcher --env-file /path/to/watcher.env`. Already-set process
environment variables take precedence over values in the file.

The tables below show **application defaults**, not Helm defaults. Helm supplies
values through a ConfigMap and Secret and can override those defaults. For
example, the application enables telemetry by default, while the checked-in
chart disables it. Review your Helm overrides before deployment.

- `None` means there is no application default.
- Relative filesystem paths resolve from the process working directory.
- Application boolean settings accept `1`, `true`, `yes`, `y`, and `on`
  (case-insensitive) as true. Other non-empty values are false. Unset or blank
  values use the default. Prefer explicit `true` or `false`.
- Numeric settings must use the expected numeric format. Do not assume an empty
  string behaves like an omitted numeric setting.
- Certificate and key paths refer to files inside the running environment.
  For containers, mount those files; specifying a host path alone is insufficient.

## SFTP

| Variable | Required | Default | Example | Description |
| --- | --- | --- | --- | --- |
| `SFTP_HOST` | Yes | None | `sftp.example.com` | SFTP server hostname or IP address. |
| `SFTP_PORT` | No | `22` | `22` | SFTP server port. |
| `SFTP_USERNAME` | Yes | None | `sftp-user` | Username used to authenticate to SFTP. |
| `SFTP_PASSWORD` | When `SFTP_CREDENTIAL_SOURCE=config` | None | `<sftp-password>` | Password used for SFTP password authentication. Store as a secret. |
| `SFTP_REMOTE_DIR` | Yes | None | `upload` | Remote directory to scan for bundles. |
| `SFTP_LOCAL_DIR` | Yes | None | `/data/watcher_local_directory` | Local directory where downloaded bundles are stored. |
| `SFTP_STATE_STORE_DIR` | Yes | None | `/data/watcher_state_store` | Local directory containing the download state database. |
| `SFTP_POLL_INTERVAL_SECONDS` | No | `10` | `10` | Delay between SFTP polling cycles. |
| `SFTP_WALK_MAX_DEPTH` | No | `1` | `3` | Maximum directory depth to walk under `SFTP_REMOTE_DIR`. |
| `SFTP_EXCLUDE_DIRS` | No | None | `archive,processed,failed` | Comma-separated remote directory names to skip while walking. |
| `SFTP_CREDENTIAL_SOURCE` | No | `config` | `config` | Source for SFTP credentials. Supported values are `config` and `cyberark_ccp`. |

## SFTP CyberArk CCP

These values are used when `SFTP_CREDENTIAL_SOURCE=cyberark_ccp`.

| Variable | Required | Default | Example | Description |
| --- | --- | --- | --- | --- |
| `SFTP_CYBERARK_CCP_BASE_URL` | Yes | None | `https://cyberark.example.com` | CyberArk CCP base URL. |
| `SFTP_CYBERARK_CCP_APP_ID` | Yes | None | `sftp-watcher` | CyberArk CCP application ID. |
| `SFTP_CYBERARK_CCP_SAFE` | Yes | None | `SFTP-SAFE` | CyberArk safe containing the SFTP credential. |
| `SFTP_CYBERARK_CCP_OBJECT_NAME` | Yes | None | `sftp-password-object` | CyberArk object name for the SFTP password. |
| `SFTP_CYBERARK_CCP_TIMEOUT_SECONDS` | No | `10` | `10` | CyberArk request timeout in seconds. |
| `SFTP_CYBERARK_CCP_VERIFY_TLS` | No | `true` | `true` | Whether to verify CyberArk TLS certificates. |
| `SFTP_CYBERARK_CCP_CA_BUNDLE_PATH` | No | None | `/etc/certs/company-ca.pem` | Optional custom CA bundle for CyberArk TLS verification. |
| `SFTP_CYBERARK_CCP_FOLDER` | No | None | `Root` | Optional CyberArk folder name. |
| `SFTP_CYBERARK_CCP_REASON` | No | None | `sftp-watcher` | Optional reason sent to CyberArk when retrieving credentials. |
| `SFTP_CYBERARK_CCP_CLIENT_CERT_PATH` | No | None | `/etc/certs/client.crt` | Optional client certificate path for mutual TLS. |
| `SFTP_CYBERARK_CCP_CLIENT_KEY_PATH` | No | None | `/etc/certs/client.key` | Optional client key path for mutual TLS. |

## Git Publishing

| Variable | Required | Default | Example | Description |
| --- | --- | --- | --- | --- |
| `GIT_TENANT_REMOTE_URLS_JSON` | Unless `GIT_REMOTE_URL` is set | None | `{"tenant-a":"https://gitlab.example.com/group/tenant-a.git"}` | JSON object mapping tenant IDs to Git remote URLs. |
| `GIT_REMOTE_URL` | Unless tenant mapping is used | None | `https://gitlab.example.com/group/default.git` | Fallback Git remote URL used when no tenant-specific URL is configured. |
| `GIT_BRANCH` | No | `main` | `main` | Source branch cloned before publishing bundle content. |
| `GIT_BRANCH_TEMPLATE` | No | `{project_name}/{project_version}` | `release/{tenant_id}/{project_name}/{project_version}` | Template used to generate the release branch name. |
| `GIT_USERNAME` | No | None | `git-user` | Optional username for Git HTTPS authentication. |
| `GIT_PASSWORD` | No | None | `<git-token>` | Optional password or token for Git HTTPS authentication. Store as a secret. |
| `GIT_AUTHOR_NAME` | No | `sftp-watcher` | `sftp-watcher` | Git author name used for commits created by the watcher. |
| `GIT_AUTHOR_EMAIL` | No | `sftp-watcher@example.com` | `sftp-watcher@example.com` | Git author email used for commits created by the watcher. |
| `GIT_TIMEOUT_SECONDS` | No | `60` | `120` | Timeout for each Git command. |

## Bundle Processing

| Variable | Required | Default | Example | Description |
| --- | --- | --- | --- | --- |
| `BUNDLE_FILENAME_METADATA_SEPARATOR` | No | `-+` | `-+` | Separator used to extract filename metadata from bundle names. Must not be empty or whitespace. |
| `BUNDLE_CONTAINER_IMAGE_DIRS` | No | `images,image,container-images,oci-images` | `offline-images,image-archives` | Comma-separated directory names removed before publishing bundle content to Git. |

## Telemetry

| Variable | Required | Default | Example | Description |
| --- | --- | --- | --- | --- |
| `SFTP_WATCHER_TELEMETRY_ENABLED` | No | `true` | `false` | Enables OpenTelemetry trace and log export. |
| `SFTP_WATCHER_TELEMETRY_VERIFY_TLS` | No | `true` | `false` | Whether OTLP HTTPS exports verify TLS certificates. |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | When telemetry is enabled and SDK default is not suitable | OpenTelemetry SDK default | `http://localhost:4318` | OTLP endpoint for a collector or backend such as Dynatrace ActiveGate. |
| `OTEL_EXPORTER_OTLP_HEADERS` | No | None | `Authorization=Api-Token <token>` | Optional OTLP headers, commonly used for backend authentication. Store as a secret. |

The application explicitly creates OTLP HTTP/protobuf exporters. It does not
switch to gRPC based on an environment variable. Configure an HTTP OTLP receiver
(for example, port 4318). TLS verification settings apply to HTTPS; plain HTTP
does not perform TLS certificate verification.

Disabling telemetry stops application trace and log export; console and local
file logging still work. This table covers the common shared OTLP settings.
Exporter-specific environment variables may also be read by the installed SDK.

## Logging

| Variable | Required | Default | Example | Description |
| --- | --- | --- | --- | --- |
| `SFTP_WATCHER_LOG_FILE` | No | None | `/data/logs/sftp-watcher.log` | Optional local log file path. Only logs are written locally, not traces. |

Console logging is configured at INFO level. Setting `SFTP_WATCHER_LOG_FILE`
adds a file handler alongside the console handler. Parent directories are created
if possible, and the process must have permission to write there. The current
file handler has no automatic log rotation.

## Cleanup

| Variable | Required | Default | Example | Description |
| --- | --- | --- | --- | --- |
| `CLEANUP_LOCAL_FILES_ENABLED` | No | `true` | `true` | Enables recursive age-based file cleanup under `SFTP_LOCAL_DIR`. |
| `LOCAL_FILE_RETENTION_DAYS` | No | `30` | `30` | Age threshold in days, measured using each file's modification time. |
| `CLEANUP_INTERVAL_SECONDS` | No | `3600` | `3600` | Minimum interval between cleanup runs; checked after polling, not by a separate timer. |

Cleanup skips filenames ending in `.tmp` and does not check whether processing
succeeded. Old pending or failed files can therefore be deleted too. Keep
`SFTP_STATE_STORE_DIR` and local logs outside the downloaded-file directory.
Cleanup does not delete database records or files on the SFTP server.

## Helm Value Mapping

Use these keys in your Helm override file. The chart converts them into
environment variables. Comma-separated fields shown below are strings.

| Environment variable | Helm value |
| --- | --- |
| `SFTP_HOST` | `config.sftp.host` |
| `SFTP_PORT` | `config.sftp.port` |
| `SFTP_USERNAME` | `config.sftp.username` |
| `SFTP_PASSWORD` | `secret.sftpPassword` |
| `SFTP_REMOTE_DIR` | `config.sftp.remoteDir` |
| `SFTP_LOCAL_DIR` | `config.sftp.localDir` |
| `SFTP_STATE_STORE_DIR` | `config.sftp.state_store_dir` |
| `SFTP_POLL_INTERVAL_SECONDS` | `config.sftp.pollIntervalSeconds` |
| `SFTP_WALK_MAX_DEPTH` | `config.sftp.walkMaxDepth` |
| `SFTP_EXCLUDE_DIRS` | `config.sftp.excludeDirs` |
| `SFTP_CREDENTIAL_SOURCE` | `config.sftp.credentialSource` |
| `GIT_TENANT_REMOTE_URLS_JSON` | `config.git.tenantRemoteUrls` (YAML mapping serialized to JSON) |
| `GIT_REMOTE_URL` | `config.git.remoteUrl` |
| `GIT_BRANCH` | `config.git.branch` |
| `GIT_BRANCH_TEMPLATE` | `config.git.branchTemplate` |
| `GIT_USERNAME` | `config.git.username` |
| `GIT_PASSWORD` | `secret.gitPassword` |
| `GIT_AUTHOR_NAME` | `config.git.authorName` |
| `GIT_AUTHOR_EMAIL` | `config.git.authorEmail` |
| `GIT_TIMEOUT_SECONDS` | `config.git.timeoutSeconds` |
| `BUNDLE_FILENAME_METADATA_SEPARATOR` | `config.bundle.filenameMetadataSeparator` |
| `BUNDLE_CONTAINER_IMAGE_DIRS` | `config.bundle.containerImageDirs` |
| `SFTP_WATCHER_TELEMETRY_ENABLED` | `config.telemetry.enabled` |
| `SFTP_WATCHER_TELEMETRY_VERIFY_TLS` | `config.telemetry.verifyTls` |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `config.telemetry.otlpEndpoint` |
| `OTEL_EXPORTER_OTLP_HEADERS` | `secret.otlpHeaders` |
| `SFTP_WATCHER_LOG_FILE` | `config.logging.file` |
| `CLEANUP_LOCAL_FILES_ENABLED` | `config.cleanup.localFilesEnabled` |
| `LOCAL_FILE_RETENTION_DAYS` | `config.cleanup.localFileRetentionDays` |
| `CLEANUP_INTERVAL_SECONDS` | `config.cleanup.intervalSeconds` |

SFTP CyberArk settings map under `config.sftp.cyberarkCcp`:

| Environment suffix after `SFTP_CYBERARK_CCP_` | Helm field |
| --- | --- |
| `BASE_URL` | `baseUrl` |
| `APP_ID` | `appId` |
| `SAFE` | `safe` |
| `OBJECT_NAME` | `objectName` |
| `TIMEOUT_SECONDS` | `timeoutSeconds` |
| `VERIFY_TLS` | `verifyTls` |
| `CA_BUNDLE_PATH` | `caBundlePath` |
| `FOLDER` | `folder` |
| `REASON` | `reason` |
| `CLIENT_CERT_PATH` | `clientCertPath` |
| `CLIENT_KEY_PATH` | `clientKeyPath` |

When using `secret.existingSecret`, supply keys such as `SFTP_PASSWORD` and
`GIT_PASSWORD` in that Kubernetes Secret; the chart does not populate it from
`secret.sftpPassword` or `secret.gitPassword`. See the deployment guide for
Secret creation and PVC configuration.

## Settings Not Active in the Current Application

These settings may still appear in legacy code or chart templates, but are not
supported controls for the current runtime:

- `AAP_*`, including AAP CyberArk settings: the current startup path does not
  load AAP configuration or launch AAP jobs. Setting these variables does not
  enable AAP. Their configuration tables have been removed from this reference.
- `SFTP_PRIVATE_KEY_PATH` / `config.sftp.privateKeyPath`: parsed by the config
  loader, but not passed to the SFTP client during application startup. Setting
  it does not enable key-file authentication or replace the required password.
- `OTEL_EXPORTER_OTLP_PROTOCOL` / `config.telemetry.otlpProtocol`: still emitted
  by the chart, but does not select a different exporter in this application.
  The implemented exporter transport is HTTP/protobuf.

Telemetry and CyberArk TLS flags do not configure Git TLS behavior. There is no
application-level `GIT_VERIFY_TLS` setting; Git commands inherit the process
environment and Git's own configuration.
