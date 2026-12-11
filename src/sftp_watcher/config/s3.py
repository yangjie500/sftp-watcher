import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from sftp_watcher.config.utils import bool_env, optional_path, required

S3AddressingStyle = Literal["path", "virtual", "auto"]


@dataclass(frozen=True)
class S3ArchiveConfig:
    enabled: bool = False
    endpoint_url: str | None = None
    bucket: str | None = None
    prefix: str = "incoming"
    region: str | None = None
    addressing_style: S3AddressingStyle = "path"
    ca_bundle_path: Path | None = None

    @classmethod
    def from_env(cls) -> "S3ArchiveConfig":
        # Disabled archiving must not require credentials or storage configuration.
        if not bool_env("S3_ARCHIVE_ENABLED", default=False):
            return cls()

        endpoint_url = required("S3_ARCHIVE_ENDPOINT_URL").strip()
        _validate_endpoint_url(endpoint_url)
        bucket = required("S3_ARCHIVE_BUCKET").strip()
        if not bucket or any(char.isspace() or char in "/\\" for char in bucket):
            raise ValueError(
                "S3_ARCHIVE_BUCKET must be a bucket name, not a URL or path"
            )

        region = required("S3_ARCHIVE_REGION").strip()
        if not region or any(char.isspace() for char in region):
            raise ValueError("S3_ARCHIVE_REGION must be a non-empty region name")

        prefix = os.getenv("S3_ARCHIVE_PREFIX", cls.prefix).strip("/")
        if "\\" in prefix or (
            prefix and any(part in {"", ".", ".."} for part in prefix.split("/"))
        ):
            raise ValueError(
                "S3_ARCHIVE_PREFIX must use slash-separated directory names"
            )

        addressing_style = _addressing_style(
            os.getenv("S3_ARCHIVE_ADDRESSING_STYLE", cls.addressing_style)
        )
        ca_bundle_path = optional_path("S3_ARCHIVE_CA_BUNDLE_PATH")
        if ca_bundle_path is not None and not ca_bundle_path.is_file():
            raise ValueError("S3_ARCHIVE_CA_BUNDLE_PATH must point to an existing file")

        return cls(
            enabled=True,
            endpoint_url=endpoint_url,
            bucket=bucket,
            prefix=prefix,
            region=region,
            addressing_style=addressing_style,
            ca_bundle_path=ca_bundle_path,
        )


def _addressing_style(value: str) -> S3AddressingStyle:
    if value == "path":
        return "path"
    if value == "virtual":
        return "virtual"
    if value == "auto":
        return "auto"
    raise ValueError("S3_ARCHIVE_ADDRESSING_STYLE must be path, virtual, or auto")


def _validate_endpoint_url(value: str) -> None:
    try:
        parsed = urlsplit(value)
        port = parsed.port
        valid = (
            parsed.scheme in {"http", "https"}
            and bool(parsed.hostname)
            and parsed.username is None
            and parsed.password is None
            and not parsed.query
            and not parsed.fragment
            and not any(char.isspace() for char in value)
            and (port is None or port > 0)
        )
    except ValueError:
        valid = False
    if not valid:
        # Do not echo the endpoint: a malformed URL may contain credentials.
        raise ValueError(
            "S3_ARCHIVE_ENDPOINT_URL must be an HTTP(S) URL with a host and valid "
            "port, without credentials, query parameters, or fragments"
        )
