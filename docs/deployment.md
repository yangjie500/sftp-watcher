# 1. Deployment

This guide covers running SFTP Watcher locally and deploying it with Helm.
The watcher downloads bundles from SFTP, prepares their contents, pushes them to
Git, and records processing state in `download_state.sqlite3`. It can optionally
archive the original tarball to S3-compatible storage before processing it.

For the Windows air-gapped ZIP with bundled Python and Git, see
[Windows Air-Gapped Bundle](windows-airgap.md).

## Prerequisites

- An SFTP server, a readable upload directory, and SFTP credentials.
- A Git repository with an existing base branch (for example, `main`) and an
  account allowed to clone and push release branches.
- Valid input bundles following the [bundle format](bundle-format.md).
- A repository mapping for each filename's tenant ID. For example,
  `tenant-a-+frontend-+1.0.0.tar.gz.bundle` needs a `tenant-a` mapping.

The examples use password-based SFTP and HTTPS Git authentication. AAP credentials
are not required for the current Git publishing flow. See
[Configuration](configuration.md) for the complete settings reference.

## Local Deployment

### 1. Install and Get the Source

Install Git, uv, and Python 3.11 (selected by the repository's
`.python-version`). Git must remain available on `PATH` when the application
runs. These commands use a Linux/macOS shell:

```bash
git clone https://github.com/yangjie500/sftp-watcher.git
cd sftp-watcher
git checkout <release-tag>
git --version
uv --version
uv sync --locked --no-dev
uv run --no-sync sftp-watcher --version
```

Replace `<release-tag>` with the release to deploy. Run the remaining commands
from the repository root. `uv sync` creates `.venv` and installs the application
and locked dependencies.

### 2. Configure the Application

Create a private `.env` in the repository root using this minimal example.
Replace the host, credentials, and repository URL:

```dotenv
SFTP_HOST=sftp.example.com
SFTP_PORT=22
SFTP_USERNAME=sftp-user
SFTP_PASSWORD='replace-with-sftp-password'
SFTP_CREDENTIAL_SOURCE=config
SFTP_REMOTE_DIR=upload
SFTP_LOCAL_DIR=./data/downloads
SFTP_STATE_STORE_DIR=./data/state
SFTP_POLL_INTERVAL_SECONDS=10

GIT_TENANT_REMOTE_URLS_JSON='{"tenant-a":"https://gitlab.example.com/group/tenant-a.git"}'
GIT_BRANCH=main
GIT_BRANCH_TEMPLATE=release/{tenant_id}/{project_name}/{project_version}
GIT_USERNAME=git-user
GIT_PASSWORD='replace-with-git-token'
GIT_AUTHOR_NAME=sftp-watcher
GIT_AUTHOR_EMAIL=sftp-watcher@example.com

BUNDLE_FILENAME_METADATA_SEPARATOR=-+
BUNDLE_CONTAINER_IMAGE_DIRS=images,image,container-images,oci-images
SFTP_WATCHER_TELEMETRY_ENABLED=false
CLEANUP_LOCAL_FILES_ENABLED=true
LOCAL_FILE_RETENTION_DAYS=30
CLEANUP_INTERVAL_SECONDS=3600
```

Keep `.env` out of source control. `.env-sample` contains additional options;
review its values before using it. Existing environment variables take precedence
over `.env`. Relative paths resolve from the working directory.
Telemetry is disabled here so the first run does not require a collector.

### 3. Initialize the Database

```bash
mkdir -p data/downloads data/state
uv run --no-sync alembic upgrade head
uv run --no-sync alembic current
```

Alembic loads the root `.env` and uses `SFTP_STATE_STORE_DIR` to create or migrate
`data/state/download_state.sqlite3`. Run migrations before starting the watcher.

### 4. Start and Verify

```bash
uv run --no-sync sftp-watcher --env-file .env
```

The watcher runs in the foreground and logs to the console. Stop it with
`Ctrl+C`. For unattended operation, use a process supervisor configured with
the repository root as the working directory.

Upload a new valid test bundle to the SFTP directory. Check the processing logs,
the generated release branch in Git, and its `release.json` and prepared
contents. An already-recorded file may be skipped; use a new test filename.

The watcher accepts a different `--env-file`, but Alembic does not use that
CLI option. With a custom environment file, supply the same
`SFTP_STATE_STORE_DIR` to migrations through the environment.

## Helm Deployment

### 1. Prepare the Cluster

Install Helm and kubectl and configure access to your cluster. Use the source
checkout containing `charts/sftp-watcher` for the intended release.
The cluster needs access to SFTP, Git, and the image registry, plus storage
suitable for the SQLite state database.

```bash
kubectl get nodes
kubectl get storageclass
kubectl create namespace sftp-watcher
```

Skip namespace creation if it already exists. Choose an existing StorageClass
for the values below. Mounted directories must be writable by the application's
non-root user under your cluster's security policy.

### 2. Create the Credentials Secret

Create a private `watcher-secrets.env` file containing:

```dotenv
SFTP_PASSWORD=replace-with-sftp-password
GIT_PASSWORD=replace-with-git-token
```

Use literal values without surrounding quotes in this kubectl env file.
Keep it out of source control. Create the Secret:

```bash
kubectl create secret generic watcher-credentials \
  --namespace sftp-watcher \
  --from-env-file=watcher-secrets.env
```

### 3. Configure Helm

Create `my-values.yaml` with the following content. Replace `<release-tag>`,
`<storage-class>`, and the connection details. Select a published image tag;
changing a chart value does not publish an image.

```yaml
replicaCount: 1
image:
  repository: ghcr.io/yangjie500/sftp-watcher
  tag: "3.0.2"
config:
  sftp:
    host: sftp.example.com
    port: 22
    username: sftp-user
    credentialSource: config
    remoteDir: upload
    localDir: /data/watcher_local_directory
    state_store_dir: /data/watcher_state_store
  git:
    remoteUrl: ""
    tenantRemoteUrls:
      tenant-a: https://gitlab.example.com/group/tenant-a.git
    branch: main
    branchTemplate: "release/{tenant_id}/{project_name}/{project_version}"
    username: git-user
    authorName: sftp-watcher
    authorEmail: sftp-watcher@example.com
  bundle:
    filenameMetadataSeparator: "-+"
    containerImageDirs: "images,image,container-images,oci-images"
  telemetry:
    enabled: false
  cleanup:
    localFilesEnabled: true
    localFileRetentionDays: 30
    intervalSeconds: 3600
secret:
  create: false
  existingSecret: watcher-credentials
persistence:
  enabled: true
  downloadedFiles:
    existingClaim: ""
    storageClassName: "<storage-class>"
    size: 5Gi
  stateStore:
    existingClaim: ""
    storageClassName: "<storage-class>"
    size: 1Gi
migrations:
  enabled: true
databaseAdmin:
  enabled: false
  route:
    enabled: false
```

The checked-in chart values contain environment-specific defaults, including
existing PVC names. Override those explicitly. Helm merges maps: review the
rendered tenant mapping and set unwanted default tenant keys to `null` in your
override file to remove them.

Use one watcher replica for this setup; multiple replicas do not coordinate
processing. The initial configuration disables the database admin UI and its
OpenShift Route so ordinary Kubernetes does not need the Route resource type.

### 4. Select New or Existing Storage

The example sets both `existingClaim` values to `""`, asking Helm to create two
PVCs: one for downloaded files and one for the SQLite state database.

To reuse storage, set existing **PVC names**, not PV names:

```yaml
persistence:
  enabled: true
  downloadedFiles:
    existingClaim: watcher-downloads-pvc
  stateStore:
    existingClaim: watcher-state-pvc
```

Both claims must exist in the deployment namespace. When `existingClaim` is set,
the chart mounts that claim and skips creating it. Chart size and StorageClass
settings do not modify an existing claim.

### 5. Validate and Install

Run from the repository root:

```bash
helm lint --strict ./charts/sftp-watcher -f my-values.yaml
helm template watcher ./charts/sftp-watcher \
  --namespace sftp-watcher -f my-values.yaml
helm upgrade --install watcher ./charts/sftp-watcher \
  --namespace sftp-watcher --create-namespace \
  -f my-values.yaml --wait --timeout 5m
```

Review the rendered image, tenant mapping, Secret name, and PVC names before
installing. The `db-migrate` init container runs `alembic upgrade head` against
the state-store volume before the watcher starts.

### 6. Verify

```bash
kubectl get pods,pvc -n sftp-watcher
kubectl rollout status deployment/watcher-sftp-watcher -n sftp-watcher
kubectl logs deployment/watcher-sftp-watcher -n sftp-watcher -c db-migrate
kubectl logs deployment/watcher-sftp-watcher -n sftp-watcher -c sftp-watcher --follow
```

These names assume release name `watcher` with no chart name overrides.
PVCs should be bound and the watcher should be running. Pod readiness alone does
not prove SFTP/Git connectivity: upload a new valid test bundle and verify the
Git branch and `release.json` as in the local walkthrough.

For startup failures, inspect events:

```bash
kubectl describe pod -n sftp-watcher <pod-name>
```

Common causes include missing PVCs, an unavailable StorageClass, unwritable
storage, missing Secret keys, and an unpublished image tag.

## Optional S3 Archiving

Use a release/image built from the S3-enabled source and updated `uv.lock`.
Older images, including the chart's current `3.0.2` default, do not gain S3 support
by setting environment variables. Update `image.tag` to your newly built image;
the same applies to rebuilding the Windows ZIP. `boto3` is a production dependency;
`boto3-stubs[s3]` is development-only. No AWS CLI is needed.

Provision an existing bucket and credentials that allow uploads, including
multipart uploads, and network access from the watcher to your internal endpoint.
Confirm its signing region and CA trust. Archiving is disabled by default and Git
configuration remains required when enabling it.

### Local Configuration

Add to your private `.env` (replace the endpoint, bucket, region, and credentials):

```dotenv
S3_ARCHIVE_ENABLED=true
S3_ARCHIVE_ENDPOINT_URL=https://s3.example.internal
S3_ARCHIVE_BUCKET=bundle-archive
S3_ARCHIVE_PREFIX=incoming
S3_ARCHIVE_REGION=us-east-1
S3_ARCHIVE_ADDRESSING_STYLE=path
S3_ARCHIVE_CA_BUNDLE_PATH=/etc/sftp-watcher/certs/s3-ca.pem
AWS_ACCESS_KEY_ID=replace-with-access-key
AWS_SECRET_ACCESS_KEY=replace-with-secret-key
# AWS_SESSION_TOKEN=replace-with-session-token
```

Omit the CA variable when the endpoint is already trusted by the SDK. Otherwise,
place the PEM bundle at the configured path, readable by the runtime account.
Omit the AWS variables when using another SDK credential provider. Do not use
production credentials in a committed example or container image.

### Helm Configuration

Add the AWS credential keys above to the private `watcher-secrets.env` from the
earlier deployment steps. Keep its SFTP and Git credentials too. Update that
existing Secret without displaying the values:

```bash
kubectl create secret generic watcher-credentials \
  --namespace sftp-watcher --from-env-file=watcher-secrets.env \
  --dry-run=client -o yaml | kubectl apply -f -
```

For an internal CA, create a ConfigMap containing only the public CA certificate
bundle (never include a private key):

```bash
kubectl create configmap watcher-s3-ca --namespace sftp-watcher \
  --from-file=s3-ca.pem=/path/to/internal-ca.pem \
  --dry-run=client -o yaml | kubectl apply -f -
```

Merge this into `my-values.yaml`, preserving your existing volumes and mounts:

```yaml
config:
  s3Archive:
    enabled: true
    endpointUrl: https://s3.example.internal
    bucket: bundle-archive
    prefix: incoming
    region: us-east-1
    addressingStyle: path
    caBundlePath: /etc/sftp-watcher/certs/s3/s3-ca.pem
secret:
  create: false
  existingSecret: watcher-credentials
extraVolumes:
  - name: s3-ca
    configMap:
      name: watcher-s3-ca
extraVolumeMounts:
  - name: s3-ca
    mountPath: /etc/sftp-watcher/certs/s3
    readOnly: true
```

Helm replaces lists rather than merging their items. Keep other entries in
`extraVolumes` and `extraVolumeMounts` when adding this mount. If a custom CA is
unnecessary, leave `caBundlePath: ""` and omit both CA entries. These hooks mount
the certificate in the watcher; the database migration container does not use S3.
Both the Secret and ConfigMap must exist in the release namespace.

Alternatively, chart-managed Secrets accept `secret.awsAccessKeyId`,
`secret.awsSecretAccessKey`, and `secret.awsSessionToken`. Prefer an existing Secret
to avoid putting credentials in Helm values/release history. Do not put secrets
in `config.s3Archive` or command-line `--set` arguments.

Run the Helm lint, template, and upgrade commands above. After changing only
configuration, credentials, or CA data, explicitly restart the watcher because
the chart does not add automatic rollout checksums:

```bash
kubectl rollout restart deployment/watcher-sftp-watcher -n sftp-watcher
kubectl rollout status deployment/watcher-sftp-watcher -n sftp-watcher
```

### Verify Archiving

Upload a new valid test bundle through SFTP. Look for `Archived original tarball
to S3` with the bucket and object key, inspect that object using your storage
service's tools, and confirm Git publishing follows. When telemetry is enabled,
the upload also produces an `sftp_watcher.archive_file` span.

If the upload fails, Git publishing must not occur for that file. It is marked
failed; correcting credentials alone does not retry it. Preserve the local file
and follow [failed-record recovery](troubleshooting.md#retry-a-failed-record).
Age-based local cleanup does not check processing state: review retention or
disable it during initial validation so failed uploads remain recoverable.

## Optional Settings and Upgrades

- **Telemetry:** follow [Observability](observability.md) to configure your
  collector or ActiveGate before enabling telemetry.
- **File logs:** locally, set `SFTP_WATCHER_LOG_FILE=./logs/sftp-watcher.log`.
  In Helm, set `config.logging.file` to a writable path. For persistent logs,
  mount a separate log directory outside the downloaded-file cleanup tree.
- **Database admin UI:** enable `databaseAdmin.enabled`. Keep
  `databaseAdmin.route.enabled: false` unless using OpenShift. The admin opens
  the same SQLite file through the shared state-store PVC. Keep
  `databaseAdmin.databasePath` aligned with `config.sftp.state_store_dir` plus
  `/download_state.sqlite3`.

Before upgrading, stop processing and take a consistent backup of the state
database and retained files. Review migration requirements, update the image
tag, and repeat installation and verification. See [Operations](operations.md)
for database inspection and troubleshooting, and [Release Process](release.md)
for publishing versions.
