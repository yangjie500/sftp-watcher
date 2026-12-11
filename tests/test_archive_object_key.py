import hashlib
from dataclasses import replace

import pytest

from sftp_watcher.archive.object_key import IdentityArchiveObjectKeyGenerator
from sftp_watcher.state_store.models import DownloadRecord


@pytest.fixture
def record() -> DownloadRecord:
    return DownloadRecord(
        name="bundle.tar.gz",
        remote_path="upload/bundle.tar.gz",
        local_path="downloads/bundle.tar.gz",
        size=123,
        mtime=456,
    )


def test_key_format_is_stable(record: DownloadRecord) -> None:
    generator = IdentityArchiveObjectKeyGenerator(prefix="incoming")
    digest = hashlib.sha256(b'["upload/bundle.tar.gz",123,456]').hexdigest()

    assert generator.generate(record) == f"incoming/{digest}/bundle.tar.gz"
    assert generator.generate(record) == generator.generate(record)


@pytest.mark.parametrize("prefix", ["incoming", "/incoming", "incoming/", "/incoming/"])
def test_prefix_boundary_slashes_are_normalized(
    record: DownloadRecord, prefix: str
) -> None:
    expected = IdentityArchiveObjectKeyGenerator(prefix="incoming").generate(record)
    assert IdentityArchiveObjectKeyGenerator(prefix=prefix).generate(record) == expected


def test_empty_prefix_and_nested_prefix(record: DownloadRecord) -> None:
    key = IdentityArchiveObjectKeyGenerator().generate(record)
    assert not key.startswith("/")
    assert len(key.split("/")) == 2
    assert (
        IdentityArchiveObjectKeyGenerator(prefix="archive/incoming").generate(record)
        == f"archive/incoming/{key}"
    )


@pytest.mark.parametrize("prefix", ["../incoming", "a/./b", "a//b", "a\\b"])
def test_rejects_ambiguous_prefix(prefix: str) -> None:
    with pytest.raises(ValueError, match="Archive prefix"):
        IdentityArchiveObjectKeyGenerator(prefix=prefix)


def test_each_identity_component_changes_the_key(record: DownloadRecord) -> None:
    generator = IdentityArchiveObjectKeyGenerator()
    variants = (
        record,
        replace(record, remote_path="another/bundle.tar.gz"),
        replace(record, size=124),
        replace(record, mtime=457),
    )
    assert len({generator.generate(item) for item in variants}) == len(variants)


def test_local_path_state_and_display_name_do_not_change_key(
    record: DownloadRecord,
) -> None:
    generator = IdentityArchiveObjectKeyGenerator()
    retry = replace(
        record,
        local_path="C:\\downloads\\bundle.tar.gz",
        process_state="failed",
        name="different-display-name",
    )
    assert generator.generate(retry) == generator.generate(record)


@pytest.mark.parametrize("remote_path", ["", "/", "upload/", ".", "..", "upload/.."])
def test_rejects_remote_paths_without_a_filename(
    record: DownloadRecord, remote_path: str
) -> None:
    with pytest.raises(ValueError, match="must identify a file"):
        IdentityArchiveObjectKeyGenerator().generate(
            replace(record, remote_path=remote_path)
        )


def test_key_limit_counts_utf8_bytes(record: DownloadRecord) -> None:
    # Each escaped character encodes to two bytes; the final key also has a digest.
    filename = "\u00e9" * 480
    with pytest.raises(ValueError, match="1024 UTF-8 bytes"):
        IdentityArchiveObjectKeyGenerator().generate(
            replace(record, remote_path=f"upload/{filename}")
        )


def test_key_accepts_unicode_filename(record: DownloadRecord) -> None:
    filename = "\u00e9.tar.gz"
    key = IdentityArchiveObjectKeyGenerator().generate(
        replace(record, remote_path=f"upload/{filename}")
    )
    assert key.endswith(f"/{filename}")
