import json
from pathlib import Path

from sftp_watcher.archive.models import ArchiveResult


class ReleaseManifestWriter:
    MANIFEST_FILENAME = "release.json"

    def write(
        self,
        *,
        directory: Path,
        tenant_id: str,
        project_name: str,
        project_version: str,
        remote_tarball_path: str,
        artifact: ArchiveResult | None = None,
    ) -> Path:
        if not directory.exists():
            raise FileNotFoundError(
                f"Release manifest directory does not exist: {directory}"
            )

        if not directory.is_dir():
            raise ValueError(f"Release manifest path is not a directory: {directory}")

        manifest_path = directory / self.MANIFEST_FILENAME
        manifest: dict[str, str | dict[str, str]] = {
            "tenant_id": tenant_id,
            "project_name": project_name,
            "project_version": project_version,
            "remote_tarball_path": remote_tarball_path,
        }
        if artifact is not None:
            manifest["artifact"] = {
                "bucket": artifact.bucket,
                "object_key": artifact.object_key,
            }

        manifest_path.write_text(
            json.dumps(manifest, indent=2) + "\n",
            encoding="utf-8",
        )

        return manifest_path
