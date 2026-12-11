import logging
from unittest.mock import Mock, patch

import pytest
import requests
from opentelemetry.sdk.logs.export import InMemoryLogRecordExporter
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from sftp_watcher import telemetry


def test_disabled_telemetry_does_not_create_exporters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    span_factory = Mock()
    log_factory = Mock()
    monkeypatch.setattr(telemetry, "OTLPSpanExporter", span_factory)
    monkeypatch.setattr(telemetry, "OTLPLogExporter", log_factory)
    providers = telemetry.configure_observability(enabled=False)
    providers.shutdown()
    assert providers.log_provider is None
    assert providers.trace_provider is None
    span_factory.assert_not_called()
    log_factory.assert_not_called()


@pytest.mark.parametrize("verify_tls", [True, False])
def test_application_logs_export_with_trace_context(
    monkeypatch: pytest.MonkeyPatch, verify_tls: bool
) -> None:
    logs = InMemoryLogRecordExporter()
    spans = InMemorySpanExporter()
    log_factory = Mock(return_value=logs)
    span_factory = Mock(return_value=spans)
    monkeypatch.setattr(telemetry, "OTLPLogExporter", log_factory)
    monkeypatch.setattr(telemetry, "OTLPSpanExporter", span_factory)
    monkeypatch.setattr(telemetry, "_observability_providers", None)
    monkeypatch.setattr(telemetry, "set_logger_provider", Mock())
    monkeypatch.setattr(telemetry.trace, "set_tracer_provider", Mock())
    logger = logging.getLogger("sftp_watcher")
    monkeypatch.setattr(logger, "disabled", False)
    original_level = logger.level
    original_handlers = list(logger.handlers)
    logger.setLevel(logging.INFO)
    providers = telemetry.configure_observability(verify_tls=verify_tls)
    try:
        assert providers.trace_provider is not None
        assert providers.log_provider is not None
        assert telemetry.configure_observability() is providers
        assert len(logger.handlers) == len(original_handlers) + 1
        tracer = providers.trace_provider.get_tracer(__name__)
        with tracer.start_as_current_span("test-file-flow") as span:
            logger.info("archived original tarball")
            context = span.get_span_context()
        logger.info("outside span")
        logging.getLogger("unrelated_library").warning("not exported by app handler")
        assert providers.log_provider.force_flush()
        records = logs.get_finished_logs()
        assert len(records) == 2
        assert records[0].log_record.body == "archived original tarball"
        assert records[0].log_record.trace_id == context.trace_id
        assert records[0].log_record.span_id == context.span_id
        assert records[1].log_record.trace_id == 0
        for factory in (span_factory, log_factory):
            factory.assert_called_once()
            session = factory.call_args.kwargs["session"]
            if verify_tls:
                assert session is None
            else:
                assert isinstance(session, requests.Session)
                with patch.object(requests.Session, "send") as send:
                    session.post("https://collector.internal", verify="/custom/ca.pem")
                    send.assert_called_once()
                    assert send.call_args.kwargs["verify"] is False
                session.close()
    finally:
        for handler in list(logger.handlers):
            if handler not in original_handlers:
                logger.removeHandler(handler)
                handler.close()
        providers.shutdown()
        logger.setLevel(original_level)
