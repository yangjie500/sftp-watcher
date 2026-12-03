# 2. Building Container Images with CI/CD

This guide explains how to run the repository's GitHub Actions pipeline to build,
test, and publish the SFTP Watcher container image. For installing the resulting
image with Helm, see [Deployment](deployment.md).

Windows ZIP builds use a separate, manual-only workflow. See
[Windows Air-Gapped Bundle](windows-airgap.md); the container triggers below
do not build that artifact.

## Pipeline Entry Points

The entry workflow is [ci.yml](../.github/workflows/ci.yml). It calls the reusable
[container workflow](../.github/workflows/_container.yml).

| GitHub event | Build and CLI check | Publish to GHCR |
| --- | --- | --- |
| Open or update a pull request | Yes | No |
| Push or merge to `main` | Yes | No |
| Push a Git tag | Yes | Yes, if tests and container steps succeed |
| Push a feature branch without a PR | No | No |

There is no `workflow_dispatch` trigger, so the current workflow has no manual
**Run workflow** action. The reusable workflow uses `workflow_call` and is invoked
by CI rather than run directly.

## Before Running

- Push the intended source, Dockerfile, and dependency changes to the repository.
  Commit `pyproject.toml` and `uv.lock` together when changing dependencies.
- Ensure GitHub Actions is enabled and repository policies allow publishing to
  GitHub Container Registry (GHCR).
- The container job requests `contents: read` and `packages: write`. Registry login
  uses the workflow's `GITHUB_TOKEN`; no separate registry token is configured.
- Keep local credentials and archives out of commits and the build context.
  Review `.dockerignore` before adding new local configuration files.

The GitHub-hosted runner must download the base image, system packages, and Python
dependencies. This pipeline is not an offline build.

## Build a Feature Branch Without Publishing

From the repository root, create a branch and commit your intended changes:

```bash
git switch -c fix/container-build
git add Dockerfile
git commit -m "Fix container build"
git push -u origin fix/container-build
```

Adjust the staged files and commit message to match your change. Open a pull
request into `main`. In GitHub, open the PR's checks or **Actions > CI**, select
the run, and inspect the container job.

CI runs lint/type checks and tests on Python 3.11, 3.12, 3.13, and 3.14. The
container job waits for the test job and uses `if: always()`, so it attempts a
build even if tests failed. Publishing is disabled when tests fail.

A successful PR build validates the container but does not create a GHCR tag.
The temporary `tag_for_testing` image exists only on the runner.

## What the Container Job Does

1. Checks out the source with full Git history for tag-based package versioning.
2. Sets up Docker Buildx and logs into GHCR on non-PR runs.
3. Builds the Dockerfile's final `runtime` stage and loads it as `tag_for_testing`.
4. Runs `docker run --rm tag_for_testing --version` to check the application CLI.
5. Generates registry image tags from the Git tag plus `latest`.
6. On an eligible tag run, invokes Buildx with `push: true` to publish the image.
   Build cache may be reused in this second invocation.

The Dockerfile installs production Python dependencies using `uv sync --locked`.
Its runtime stage includes Git, the application virtualenv, migration files, and
writable directory structure, and runs as UID `65532`.

The CLI check does not exercise SFTP downloads, Git pushes, or database migrations.
Those require deployment verification. The current container workflow also has
no vulnerability scan step.

## Publish a Release Image

First merge the release changes into `main` and confirm all PR checks passed.
Update Helm's `image.tag` and `Chart.yaml` `appVersion` in the release PR when the
chart should deploy the new version. CI does not update those files for you.

Then tag the merged commit. The commands below use `3.0.3` as an example only;
choose your next unused version:

```bash
git switch main
git pull --ff-only origin main
git fetch --tags origin
git log -5 --oneline
git tag --list 3.0.3
```

Confirm the expected commit is present and the tag does not already exist. Then:

```bash
git tag -a 3.0.3 -m "Release 3.0.3"
git push origin 3.0.3
```

The pushed tag starts a new CI run. For this repository, successful publishing
produces:

```text
ghcr.io/yangjie500/sftp-watcher:3.0.3
ghcr.io/yangjie500/sftp-watcher:latest
```

The registry path is derived from `github.repository`, so forks publish under
their own owner/repository. Tags are used verbatim: `v3.0.3` would produce an image
tag of `v3.0.3`. Use the repository's plain-number convention consistently.

The workflow accepts any tag and does not enforce that its commit belongs to
`main`. Following the merge-then-tag process is the release operator's
responsibility. Every successful tag publication also updates `latest`, including
prerelease tags; use explicit version tags for deployments.

## Verify the Published Image

In GitHub, check the tag's CI run and specifically the container job's push step.
The GitHub Release job depends on `dist` and `test`, but not `container` or `lint`.
A GitHub Release appearing is therefore not proof that the image was published.
Likewise, lint failure does not currently gate container publication.

Check the repository's Packages page, then pull and inspect the image:

```bash
podman pull ghcr.io/yangjie500/sftp-watcher:3.0.3
podman run --rm ghcr.io/yangjie500/sftp-watcher:3.0.3 --version
podman run --rm --entrypoint git ghcr.io/yangjie500/sftp-watcher:3.0.3 --version
podman run --rm --entrypoint /usr/bin/python ghcr.io/yangjie500/sftp-watcher:3.0.3 --version
```

Replace the example version with the version you released. Docker can be used in
place of Podman. Private packages require registry authentication and appropriate
pull access. After verification, follow the Helm deployment guide and exercise
the SFTP-to-Git flow with a test bundle.

## Reproduce a Build Locally

From the repository root:

```bash
podman build -t localhost/sftp-watcher:ci-test .
podman run --rm localhost/sftp-watcher:ci-test --version
podman run --rm --entrypoint git localhost/sftp-watcher:ci-test --version
```

The Dockerfile currently uses the floating Chainguard `latest-dev` tag. A local
cached image and a fresh CI pull can contain different Python versions. Compare
the image digest and interpreter version in the build logs when results differ.
The CI test matrix does not constrain Python inside the container.

## Troubleshooting and Reruns

| Symptom | What to check |
| --- | --- |
| No CI run after a feature push | Open a PR; feature pushes alone are not a configured trigger. |
| Build passes but no image appears | PR and `main` runs do not publish. On a tag run, inspect test results and the push step. |
| Registry login or push denied | Check `packages: write`, repository policies, and package access for this repository. |
| Base image tag not found | Verify the tag exists and is accessible before changing `FROM`. |
| Python interpreter missing or native package build fails | Inspect the actual base-image Python version and the first compiler error. The floating base may have changed. |
| `uv sync --locked` fails after dependency edits | Regenerate and commit `uv.lock` with the matching `pyproject.toml`. |
| Container starts but cannot process bundles | Check runtime configuration, credentials, storage, and network access using the deployment guide. |

For a transient registry or network failure, open the failed CI run in GitHub
Actions and use **Re-run failed jobs**. A rerun uses the original source commit;
it does not pick up a newer Dockerfile commit. For source fixes, push to the PR
branch to trigger new checks. If a published release needs a fix, merge it and
publish a new patch tag instead of moving the existing release tag.

## Debug Images

The repository contains `_debug_container.yml`, but its caller in `ci.yml` is
commented out. Normal CI runs do not currently build or publish debug images.
For local troubleshooting, the Dockerfile's debug target can be built explicitly:

```bash
podman build --target debug -t localhost/sftp-watcher:debug .
```

For a detailed workflow reference, see [GitHub Actions](github-actions.md).
For the broader release checklist, see [Release Process](release.md).
