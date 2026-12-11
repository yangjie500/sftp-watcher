from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from sftp_watcher.archive.factory import open_s3_archiver
from sftp_watcher.config.s3 import S3ArchiveConfig


def test_disabled_does_not_create_session() -> None:
    with patch("sftp_watcher.archive.factory.boto3.session.Session") as session:
        with open_s3_archiver(S3ArchiveConfig()) as archiver:
            assert archiver is None
        session.assert_not_called()


@pytest.mark.parametrize("ca_path", [None, Path("internal-ca.pem")])
@pytest.mark.parametrize("fail", [False, True])
def test_client_configuration_and_cleanup(ca_path: Path | None, fail: bool) -> None:
    client = Mock()
    with patch("sftp_watcher.archive.factory.boto3.session.Session") as session:
        session.return_value.client.return_value = client
        config = S3ArchiveConfig(
            enabled=True,
            endpoint_url="https://s3.internal",
            bucket="archive",
            region="us-east-1",
            addressing_style="virtual",
            ca_bundle_path=ca_path,
        )

        def use_archiver() -> None:
            with open_s3_archiver(config) as archiver:
                assert archiver is not None
                if fail:
                    raise RuntimeError("later startup failure")

        if fail:
            with pytest.raises(RuntimeError, match="later startup failure"):
                use_archiver()
        else:
            use_archiver()

        kwargs = session.return_value.client.call_args.kwargs
        assert session.return_value.client.call_args.args == ("s3",)
        assert set(kwargs) == {"endpoint_url", "region_name", "verify", "config"}
        assert kwargs["endpoint_url"] == config.endpoint_url
        assert kwargs["region_name"] == config.region
        assert kwargs["verify"] == (str(ca_path) if ca_path else True)
        sdk_config = kwargs["config"]
        assert sdk_config.signature_version == "s3v4"
        assert sdk_config.connect_timeout == 10
        assert sdk_config.read_timeout == 60
        assert sdk_config.retries == {"mode": "standard", "total_max_attempts": 3}
        assert sdk_config.s3 == {"addressing_style": "virtual"}
        assert sdk_config.request_checksum_calculation == "when_required"
        assert sdk_config.response_checksum_validation == "when_required"
        client.close.assert_called_once_with()


def test_incomplete_config_fails_before_creating_client() -> None:
    with patch("sftp_watcher.archive.factory.boto3.session.Session") as session:
        with pytest.raises(ValueError, match="requires endpoint, bucket, and region"):
            with open_s3_archiver(S3ArchiveConfig(enabled=True)):
                pytest.fail("Incomplete config was accepted")
        session.assert_not_called()
