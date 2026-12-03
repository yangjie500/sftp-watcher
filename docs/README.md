# Documentation

Start with Deployment to install the application locally or on Kubernetes.

## 1. Deployment

[Deployment guide](deployment.md): local setup, Helm installation, credentials,
persistent storage, migrations, and verification.

## 2. Container CI/CD

[Container image pipeline](container-ci.md): trigger PR builds, publish release
images to GHCR, verify results, and troubleshoot failed builds.

## 3. Troubleshooting

[Troubleshooting guide](troubleshooting.md): common errors, likely causes,
diagnostic commands, and recovery steps for local and Helm deployments.

## 4. Windows Air-Gapped Bundle

[Windows bundle guide](windows-airgap.md): manual Windows builds, bundled Python
and Git, offline deployment, migrations, verification, and upgrades.

## Further Reference

- [Application Flow](application-flow.md): end-to-end runtime flow.
- [Configuration](configuration.md): environment variables and Helm value mapping.
- [Observability](observability.md): local OpenTelemetry Collector setup and validation.
- [Bundle Format](bundle-format.md): expected incoming bundle structure and generated files.
- [Git Publishing](git-publishing.md): tenant repository mapping, branch generation, and push behavior.
- [Operations](operations.md): database admin CLI, retries, logs, and common failures.
- [GitHub Actions](github-actions.md): GitHub workflow behavior.
- [Release Process](release.md): release checklist and tagging steps.
