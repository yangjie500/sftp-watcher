from pathlib import PurePosixPath

from sftp_watcher.state_store.models import DownloadRecord


class FilenameArchiveObjectKeyGenerator:
    def __init__(self, *, prefix: str = "") -> None:
        prefix = prefix.strip("/")
        if "\\" in prefix or (
            prefix and any(part in {"", ".", ".."} for part in prefix.split("/"))
        ):
            raise ValueError("Archive prefix must use slash-separated directory names")
        self._prefix = prefix

    def generate(self, record: DownloadRecord) -> str:
        filename = PurePosixPath(record.remote_path).name
        if not filename or filename in {".", ".."} or record.remote_path.endswith("/"):
            raise ValueError("Archive remote path must identify a file")

        # Same filenames intentionally share a key, regardless of remote directory
        # or file identity; a later upload may replace the previous object.
        key = filename
        if self._prefix:
            key = f"{self._prefix}/{key}"

        if len(key.encode("utf-8")) > 1024:
            raise ValueError("Archive object key exceeds 1024 UTF-8 bytes")
        return key
