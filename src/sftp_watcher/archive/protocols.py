from typing import Protocol

from sftp_watcher.archive.models import ArchiveResult
from sftp_watcher.state_store.models import DownloadRecord


class DownloadedFileArchiver(Protocol):
    def archive(self, record: DownloadRecord) -> ArchiveResult: ...
