from collections.abc import Generator
from contextlib import contextmanager

import boto3
from botocore.config import Config

from sftp_watcher.archive.object_key import FilenameArchiveObjectKeyGenerator
from sftp_watcher.archive.protocols import DownloadedFileArchiver
from sftp_watcher.archive.s3_archiver import S3DownloadedFileArchiver
from sftp_watcher.config.s3 import S3ArchiveConfig


@contextmanager
def open_s3_archiver(
    config: S3ArchiveConfig,
) -> Generator[DownloadedFileArchiver | None, None, None]:
    if not config.enabled:
        yield None
        return

    if not config.endpoint_url or not config.bucket or not config.region:
        raise ValueError("Enabled S3 archiving requires endpoint, bucket, and region")

    key_generator = FilenameArchiveObjectKeyGenerator(prefix=config.prefix)
    # Use the SDK credential chain, including refreshable credentials and tokens.
    # Only S3 stubs are installed; other service overloads remain unknown to Pyright.
    client = boto3.session.Session().client(  # pyright: ignore[reportUnknownMemberType]
        "s3",
        endpoint_url=config.endpoint_url,
        region_name=config.region,
        verify=str(config.ca_bundle_path) if config.ca_bundle_path else True,
        config=Config(
            signature_version="s3v4",
            connect_timeout=10,
            read_timeout=60,
            retries={"mode": "standard", "total_max_attempts": 3},
            s3={"addressing_style": config.addressing_style},
            # Some compatible services do not support optional checksum trailers.
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    )
    try:
        yield S3DownloadedFileArchiver(
            client=client,
            bucket=config.bucket,
            object_key_generator=key_generator,
        )
    finally:
        client.close()
