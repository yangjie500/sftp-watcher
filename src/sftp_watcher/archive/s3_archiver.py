import logging
from pathlib import Path
from typing import Any, Protocol, cast

from opentelemetry import (
    trace as trace_api,  # pyright: ignore[reportUnknownVariableType]
)

from sftp_watcher.archive.models import ArchiveResult
from sftp_watcher.archive.object_key import FilenameArchiveObjectKeyGenerator
from sftp_watcher.state_store.models import DownloadRecord

logger = logging.getLogger(__name__)
tracer: Any = cast(Any, trace_api).get_tracer(__name__)


class S3UploadClient(Protocol):
    def upload_file(self, Filename: str, Bucket: str, Key: str) -> None: ...  # noqa: N803


class S3DownloadedFileArchiver:
    def __init__(
        self,
        *,
        client: S3UploadClient,
        bucket: str,
        object_key_generator: FilenameArchiveObjectKeyGenerator,
    ) -> None:
        if not bucket or any(char.isspace() or char in "/\\" for char in bucket):
            raise ValueError("Archive bucket must be a bucket name, not a URL or path")
        self._client = client
        self._bucket = bucket
        self._object_key_generator = object_key_generator

    def archive(self, record: DownloadRecord) -> ArchiveResult:
        with tracer.start_as_current_span("sftp_watcher.archive_file") as span:
            span.set_attribute("sftp.remote_path", record.remote_path)
            span.set_attribute("sftp.file.size", record.size)
            span.set_attribute("sftp.file.mtime", record.mtime)
            span.set_attribute("s3.bucket", self._bucket)
            span.set_attribute("s3.uploaded", False)

            try:
                local_path = Path(record.local_path)
                if not local_path.is_file():
                    raise FileNotFoundError(
                        f"Archive source is missing or not a file: {local_path}"
                    )
                if local_path.stat().st_size != record.size:
                    raise ValueError(
                        "Archive source size does not match download record: "
                        f"{local_path}"
                    )

                object_key = self._object_key_generator.generate(record)
                span.set_attribute("s3.object_key", object_key)
                logger.info(
                    "Uploading original tarball to S3: remote_path=%s bucket=%s key=%s",
                    record.remote_path,
                    self._bucket,
                    object_key,
                )

                # The injected SDK client owns multipart transfer and bounded retries.
                # Retrying the entire upload here would multiply those attempts.
                self._client.upload_file(
                    Filename=str(local_path), Bucket=self._bucket, Key=object_key
                )
            except Exception:
                logger.exception(
                    "Failed to archive downloaded file: remote_path=%s bucket=%s",
                    record.remote_path,
                    self._bucket,
                )
                # The span context records the exception and sets ERROR on exit.
                raise

            span.set_attribute("s3.uploaded", True)
            logger.info(
                "Archived original tarball to S3: remote_path=%s bucket=%s key=%s",
                record.remote_path,
                self._bucket,
                object_key,
            )
            return ArchiveResult(bucket=self._bucket, object_key=object_key)
