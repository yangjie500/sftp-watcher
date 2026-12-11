from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock

import pytest

from sftp_watcher import app
from sftp_watcher.config.s3 import S3ArchiveConfig


@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("startup_fails", [False, True])
def test_application_wires_archiver_and_closes_resources(
    monkeypatch: pytest.MonkeyPatch, enabled: bool, startup_fails: bool
) -> None:
    config = Mock()
    config.sftp.log_file = None
    config.bundle.container_image_dirs = ("images", "container-images")
    config.s3.enabled = enabled
    monkeypatch.setattr(app.AppConfig, "from_env", Mock(return_value=config))
    monkeypatch.setattr(app.logging, "basicConfig", Mock())
    observability = Mock()
    repository = Mock()
    monkeypatch.setattr(
        app, "configure_observability", Mock(return_value=observability)
    )
    monkeypatch.setattr(
        app, "SQLiteDownloadRecordRepository", Mock(return_value=repository)
    )
    for name in (
        "_build_credential_provider",
        "ParamikoSFTPClient",
        "DownloadStateService",
        "GitCommandRunner",
        "MappingGitPublishTargetResolver",
        "TemplateGitPublishBranchResolver",
        "GitPreparedBundleHandler",
        "FileProcessorRouter",
        "SftpDynamicCredentialLifecycle",
        "LocalFileCleanupLifecycle",
    ):
        monkeypatch.setattr(app, name, Mock())

    archiver = Mock() if enabled else None
    closed = Mock()

    @contextmanager
    def open_archiver(received: S3ArchiveConfig):
        assert received is config.s3
        try:
            yield archiver
        finally:
            closed()

    monkeypatch.setattr(app, "open_s3_archiver", open_archiver)
    processor = Mock()
    monkeypatch.setattr(app, "TarballProcessor", processor)
    watcher = Mock()
    if startup_fails:
        watcher.side_effect = RuntimeError("watcher setup failed")
    monkeypatch.setattr(app, "SFTPWatcher", watcher)
    monkeypatch.setattr(app.time, "sleep", Mock(side_effect=KeyboardInterrupt))

    if startup_fails:
        with pytest.raises(RuntimeError, match="watcher setup failed"):
            app.start_application(Path("unused.env"))
    else:
        app.start_application(Path("unused.env"))
        watcher.return_value.poll_once.assert_called_once_with()

    assert processor.call_args.kwargs["archiver"] is archiver
    closed.assert_called_once_with()
    repository.close.assert_called_once_with()
    observability.shutdown.assert_called_once_with()
