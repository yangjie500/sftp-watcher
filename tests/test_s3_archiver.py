import logging
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from sftp_watcher.archive.object_key import IdentityArchiveObjectKeyGenerator
from sftp_watcher.archive.protocols import DownloadedFileArchiver
from sftp_watcher.archive.s3_archiver import S3DownloadedFileArchiver
from sftp_watcher.state_store.models import DownloadRecord


@pytest.fixture(autouse=True)
def enable_archive_logger(monkeypatch: pytest.MonkeyPatch) -> None:
    # Alembic's logging configuration in other tests disables existing loggers.
    monkeypatch.setattr(
        logging.getLogger("sftp_watcher.archive.s3_archiver"), "disabled", False
    )


class FakeS3Client:
    def __init__(self, error: Exception | None = None) -> None:
        self.calls: list[tuple[str, str, str]] = []
        self.contents: list[bytes] = []
        self.error = error

    def upload_file(self, Filename: str, Bucket: str, Key: str) -> None:  # noqa: N803
        self.calls.append((Filename, Bucket, Key))
        self.contents.append(Path(Filename).read_bytes())
        if self.error is not None:
            raise self.error


@pytest.fixture
def record(tmp_path: Path) -> DownloadRecord:
    local_path = tmp_path / "original.tar.gz.bundle"
    local_path.write_bytes(b"original unchanged archive bytes")
    return DownloadRecord(
        name=local_path.name,
        remote_path=f"upload/{local_path.name}",
        local_path=str(local_path),
        size=local_path.stat().st_size,
        mtime=12345,
    )


def make_archiver(client: FakeS3Client) -> S3DownloadedFileArchiver:
    return S3DownloadedFileArchiver(
        client=client,
        bucket="bundle-archive",
        object_key_generator=IdentityArchiveObjectKeyGenerator(prefix="incoming"),
    )


def test_uploads_original_file_and_returns_destination(
    record: DownloadRecord, caplog: pytest.LogCaptureFixture
) -> None:
    client = FakeS3Client()
    archiver: DownloadedFileArchiver = make_archiver(client)
    with caplog.at_level(logging.INFO):
        result = archiver.archive(record)

    assert result.bucket == "bundle-archive"
    assert result.object_key == IdentityArchiveObjectKeyGenerator(
        prefix="incoming"
    ).generate(record)
    assert client.calls == [(record.local_path, result.bucket, result.object_key)]
    assert client.contents == [b"original unchanged archive bytes"]
    assert Path(record.local_path).read_bytes() == client.contents[0]
    assert "Archived original tarball to S3" in caplog.text


def test_upload_error_propagates_without_application_retries(
    record: DownloadRecord, caplog: pytest.LogCaptureFixture
) -> None:
    error = RuntimeError("Storage unavailable")
    client = FakeS3Client(error)
    with pytest.raises(RuntimeError) as raised:
        make_archiver(client).archive(record)

    assert raised.value is error
    assert len(client.calls) == 1
    assert "Failed to archive downloaded file" in caplog.text
    assert "Archived original tarball to S3" not in caplog.text
    assert Path(record.local_path).exists()


@pytest.mark.parametrize("directory", [False, True])
def test_rejects_missing_or_non_file_source(
    record: DownloadRecord, tmp_path: Path, directory: bool
) -> None:
    client = FakeS3Client()
    source = tmp_path if directory else tmp_path / "missing.tar.gz"
    with pytest.raises(FileNotFoundError, match="missing or not a file"):
        make_archiver(client).archive(replace(record, local_path=str(source)))
    assert client.calls == []


def test_rejects_size_mismatch(record: DownloadRecord) -> None:
    client = FakeS3Client()
    with pytest.raises(ValueError, match="size does not match"):
        make_archiver(client).archive(replace(record, size=record.size + 1))
    assert client.calls == []


def test_rejects_invalid_object_key_before_upload(record: DownloadRecord) -> None:
    client = FakeS3Client()
    with pytest.raises(ValueError, match="must identify a file"):
        make_archiver(client).archive(replace(record, remote_path="upload/"))
    assert client.calls == []


def test_repeated_archives_use_the_same_key(record: DownloadRecord) -> None:
    client = FakeS3Client()
    archiver = make_archiver(client)
    first = archiver.archive(record)
    second = archiver.archive(replace(record, process_state="failed"))
    assert first == second
    # Stable keys do not promise exactly-once delivery or skip repeat uploads.
    assert len(client.calls) == 2


@pytest.mark.parametrize("bucket", ["", "   ", "s3://bucket", "bucket/path"])
def test_rejects_invalid_bucket(bucket: str) -> None:
    with pytest.raises(ValueError, match="Archive bucket"):
        S3DownloadedFileArchiver(
            client=FakeS3Client(),
            bucket=bucket,
            object_key_generator=IdentityArchiveObjectKeyGenerator(),
        )


@pytest.mark.parametrize("fails", [False, True])
def test_upload_span_is_child_of_current_span(
    record: DownloadRecord, fails: bool
) -> None:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracer = provider.get_tracer(__name__)
    client = FakeS3Client(RuntimeError("Storage unavailable") if fails else None)
    try:
        with patch("sftp_watcher.archive.s3_archiver.tracer", tracer):
            with tracer.start_as_current_span("file_flow"):
                if fails:
                    with pytest.raises(RuntimeError):
                        make_archiver(client).archive(record)
                else:
                    make_archiver(client).archive(record)

        child, parent = exporter.get_finished_spans()
        assert child.name == "sftp_watcher.archive_file"
        assert child.parent == parent.context
        assert child.attributes is not None
        assert child.attributes["s3.bucket"] == "bundle-archive"
        assert child.attributes["s3.uploaded"] is not fails
        assert child.attributes["s3.object_key"] == client.calls[0][2]
        if fails:
            assert child.status.status_code == StatusCode.ERROR
            assert (
                len([event for event in child.events if event.name == "exception"]) == 1
            )
        else:
            assert child.status.status_code != StatusCode.ERROR
    finally:
        provider.shutdown()
