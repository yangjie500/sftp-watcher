import hashlib
import json
from pathlib import PurePosixPath

from sftp_watcher.state_store.models import DownloadRecord


class IdentityArchiveObjectKeyGenerator:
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

        identity = record.identity
        # Structured serialization avoids delimiter ambiguity; keep this format stable
        # so retries and deployments continue to address the same object.
        identity_bytes = json.dumps(
            [identity.remote_path, identity.size, identity.mtime],
            ensure_ascii=True,
            separators=(",", ":"),
        ).encode("utf-8")
        identity_hash = hashlib.sha256(identity_bytes).hexdigest()
        key = f"{identity_hash}/{filename}"
        if self._prefix:
            key = f"{self._prefix}/{key}"

        if len(key.encode("utf-8")) > 1024:
            raise ValueError("Archive object key exceeds 1024 UTF-8 bytes")
        return key
