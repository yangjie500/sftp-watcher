from dataclasses import FrozenInstanceError

import pytest

from sftp_watcher.archive.models import ArchiveResult
from sftp_watcher.archive.protocols import DownloadedFileArchiver
from sftp_watcher.state_store.models import DownloadRecord


def test_archive_result_is_immutable() -> None:
    result = ArchiveResult(bucket="bundles", object_key="incoming/hash/bundle.tar.gz")

    assert result.bucket == "bundles"
    assert result.object_key == "incoming/hash/bundle.tar.gz"
    with pytest.raises(FrozenInstanceError):
        # Exercise runtime immutability without a statically invalid assignment.
        setattr(result, "bucket", "another-bucket")  # noqa: B010


def test_archiver_protocol_accepts_a_structural_implementation() -> None:
    class FakeArchiver:
        def archive(self, record: DownloadRecord) -> ArchiveResult:
            return ArchiveResult(bucket="bundles", object_key=record.remote_path)

    archiver: DownloadedFileArchiver = FakeArchiver()
    record = DownloadRecord(
        name="bundle.tar.gz",
        remote_path="upload/bundle.tar.gz",
        local_path="downloads/bundle.tar.gz",
        size=123,
        mtime=456,
    )

    assert archiver.archive(record) == ArchiveResult(
        bucket="bundles", object_key="upload/bundle.tar.gz"
    )
