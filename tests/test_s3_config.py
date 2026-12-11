import os
from pathlib import Path
from unittest.mock import patch

import pytest

from sftp_watcher.config import S3ArchiveConfig


def enabled_environment() -> dict[str, str]:
    return {
        "S3_ARCHIVE_ENABLED": "true",
        "S3_ARCHIVE_ENDPOINT_URL": "https://s3.example.internal:9000",
        "S3_ARCHIVE_BUCKET": "bundle-archive",
        "S3_ARCHIVE_REGION": "us-east-1",
    }


def test_s3_config_disabled_by_default() -> None:
    with patch.dict(os.environ, {}, clear=True):
        assert S3ArchiveConfig.from_env() == S3ArchiveConfig()


def test_disabled_s3_ignores_invalid_settings() -> None:
    with patch.dict(
        os.environ,
        {
            "S3_ARCHIVE_ENABLED": "false",
            "S3_ARCHIVE_ENDPOINT_URL": "invalid",
            "S3_ARCHIVE_ADDRESSING_STYLE": "invalid",
            "S3_ARCHIVE_CA_BUNDLE_PATH": "missing.pem",
        },
        clear=True,
    ):
        assert S3ArchiveConfig.from_env() == S3ArchiveConfig()


def test_enabled_s3_defaults_without_static_credentials() -> None:
    with patch.dict(os.environ, enabled_environment(), clear=True):
        config = S3ArchiveConfig.from_env()
    assert config.enabled is True
    assert config.endpoint_url == "https://s3.example.internal:9000"
    assert config.bucket == "bundle-archive"
    assert config.region == "us-east-1"
    assert config.prefix == "incoming"
    assert config.addressing_style == "path"
    assert config.ca_bundle_path is None


def test_s3_custom_values(tmp_path: Path) -> None:
    ca = tmp_path / "internal-ca.pem"
    ca.write_text("placeholder; certificate parsing belongs to the TLS client")
    env = enabled_environment()
    env.update(
        S3_ARCHIVE_PREFIX="/archive/bundles/",
        S3_ARCHIVE_ADDRESSING_STYLE="virtual",
        S3_ARCHIVE_CA_BUNDLE_PATH=str(ca),
        S3_ARCHIVE_ENABLED="YES",
    )
    with patch.dict(os.environ, env, clear=True):
        config = S3ArchiveConfig.from_env()
    assert config.prefix == "archive/bundles"
    assert config.addressing_style == "virtual"
    assert config.ca_bundle_path == ca


@pytest.mark.parametrize(
    "name", ["S3_ARCHIVE_ENDPOINT_URL", "S3_ARCHIVE_BUCKET", "S3_ARCHIVE_REGION"]
)
@pytest.mark.parametrize("value", [None, "", "   "])
def test_enabled_s3_requires_settings(name: str, value: str | None) -> None:
    env = enabled_environment()
    if value is None:
        env.pop(name)
    else:
        env[name] = value
    with patch.dict(os.environ, env, clear=True), pytest.raises(ValueError, match=name):
        S3ArchiveConfig.from_env()


@pytest.mark.parametrize(
    "endpoint",
    [
        "s3.example.internal",
        "ftp://s3.example.internal",
        "https://",
        "https://user:secret@s3.example.internal",
        "https://s3.example.internal?token=secret",
        "https://s3.example.internal#fragment",
        "https://s3.example.internal:bad",
        "https://s3.example.internal:70000",
        "https://s3.example.internal:0",
        "https://bad host",
        "https://[invalid",
    ],
)
def test_rejects_invalid_endpoint_without_leaking_secrets(endpoint: str) -> None:
    env = enabled_environment()
    env["S3_ARCHIVE_ENDPOINT_URL"] = endpoint
    with patch.dict(os.environ, env, clear=True), pytest.raises(ValueError) as error:
        S3ArchiveConfig.from_env()
    assert "S3_ARCHIVE_ENDPOINT_URL" in str(error.value)
    assert "secret" not in str(error.value)


@pytest.mark.parametrize("endpoint", ["http://localhost:9000", "https://[::1]:9000"])
def test_accepts_internal_endpoints(endpoint: str) -> None:
    env = enabled_environment()
    env["S3_ARCHIVE_ENDPOINT_URL"] = endpoint
    with patch.dict(os.environ, env, clear=True):
        assert S3ArchiveConfig.from_env().endpoint_url == endpoint


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("S3_ARCHIVE_BUCKET", "s3://bucket"),
        ("S3_ARCHIVE_BUCKET", "bucket/path"),
        ("S3_ARCHIVE_BUCKET", "two buckets"),
        ("S3_ARCHIVE_REGION", "two regions"),
        ("S3_ARCHIVE_PREFIX", "../archive"),
        ("S3_ARCHIVE_PREFIX", "a//b"),
        ("S3_ARCHIVE_PREFIX", "a\\b"),
        ("S3_ARCHIVE_ADDRESSING_STYLE", "invalid"),
    ],
)
def test_rejects_invalid_s3_values(name: str, value: str) -> None:
    env = enabled_environment()
    env[name] = value
    with patch.dict(os.environ, env, clear=True), pytest.raises(ValueError, match=name):
        S3ArchiveConfig.from_env()


def test_empty_prefix_and_auto_addressing_are_allowed() -> None:
    env = enabled_environment()
    env.update(S3_ARCHIVE_PREFIX="", S3_ARCHIVE_ADDRESSING_STYLE="auto")
    with patch.dict(os.environ, env, clear=True):
        config = S3ArchiveConfig.from_env()
    assert config.prefix == ""
    assert config.addressing_style == "auto"


@pytest.mark.parametrize("is_directory", [True, False])
def test_ca_path_must_be_a_file(tmp_path: Path, is_directory: bool) -> None:
    env = enabled_environment()
    env["S3_ARCHIVE_CA_BUNDLE_PATH"] = str(
        tmp_path if is_directory else tmp_path / "missing.pem"
    )
    with (
        patch.dict(os.environ, env, clear=True),
        pytest.raises(ValueError, match="S3_ARCHIVE_CA_BUNDLE_PATH"),
    ):
        S3ArchiveConfig.from_env()
