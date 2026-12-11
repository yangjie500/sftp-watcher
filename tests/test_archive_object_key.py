from dataclasses import replace

import pytest

from sftp_watcher.archive.object_key import FilenameArchiveObjectKeyGenerator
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
    generator = FilenameArchiveObjectKeyGenerator(prefix="incoming")

    assert generator.generate(record) == "incoming/bundle.tar.gz"
    assert generator.generate(record) == generator.generate(record)


@pytest.mark.parametrize("prefix", ["incoming", "/incoming", "incoming/", "/incoming/"])
def test_prefix_boundary_slashes_are_normalized(
    record: DownloadRecord, prefix: str
) -> None:
    expected = FilenameArchiveObjectKeyGenerator(prefix="incoming").generate(record)
    assert FilenameArchiveObjectKeyGenerator(prefix=prefix).generate(record) == expected


def test_empty_prefix_and_nested_prefix(record: DownloadRecord) -> None:
    key = FilenameArchiveObjectKeyGenerator().generate(record)
    assert key == "bundle.tar.gz"
    assert (
        FilenameArchiveObjectKeyGenerator(prefix="archive/incoming").generate(record)
        == f"archive/incoming/{key}"
    )


@pytest.mark.parametrize("prefix", ["../incoming", "a/./b", "a//b", "a\\b"])
def test_rejects_ambiguous_prefix(prefix: str) -> None:
    with pytest.raises(ValueError, match="Archive prefix"):
        FilenameArchiveObjectKeyGenerator(prefix=prefix)


def test_same_filename_shares_key_despite_different_identity(
    record: DownloadRecord,
) -> None:
    generator = FilenameArchiveObjectKeyGenerator()
    variants = (
        record,
        replace(record, remote_path="another/bundle.tar.gz"),
        replace(record, size=124),
        replace(record, mtime=457),
    )
    assert {generator.generate(item) for item in variants} == {"bundle.tar.gz"}


def test_different_filenames_have_different_keys(record: DownloadRecord) -> None:
    generator = FilenameArchiveObjectKeyGenerator(prefix="incoming")
    assert generator.generate(replace(record, remote_path="upload/other.bundle")) == (
        "incoming/other.bundle"
    )
    assert generator.generate(record) == "incoming/bundle.tar.gz"


def test_local_path_state_and_display_name_do_not_change_key(
    record: DownloadRecord,
) -> None:
    generator = FilenameArchiveObjectKeyGenerator()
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
        FilenameArchiveObjectKeyGenerator().generate(
            replace(record, remote_path=remote_path)
        )


def test_key_limit_counts_utf8_bytes(record: DownloadRecord) -> None:
    # Each escaped character encodes to two bytes.
    filename = "\u00e9" * 513
    with pytest.raises(ValueError, match="1024 UTF-8 bytes"):
        FilenameArchiveObjectKeyGenerator().generate(
            replace(record, remote_path=f"upload/{filename}")
        )


def test_key_accepts_unicode_filename(record: DownloadRecord) -> None:
    filename = "\u00e9.tar.gz"
    key = FilenameArchiveObjectKeyGenerator().generate(
        replace(record, remote_path=f"upload/{filename}")
    )
    assert key == filename


def test_key_limit_includes_prefix(record: DownloadRecord) -> None:
    generator = FilenameArchiveObjectKeyGenerator(prefix="incoming")
    filename = "a" * (1024 - len("incoming/"))
    assert len(generator.generate(replace(record, remote_path=filename))) == 1024
    with pytest.raises(ValueError, match="1024 UTF-8 bytes"):
        generator.generate(replace(record, remote_path=filename + "a"))
