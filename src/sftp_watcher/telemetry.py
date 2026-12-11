import logging
from dataclasses import dataclass
from typing import Any

import requests
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.logging.handler import (  # pyright: ignore[reportMissingTypeStubs]
    LoggingHandler,
)
from opentelemetry.logs import set_logger_provider
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor


@dataclass
class ObservabilityProviders:
    trace_provider: TracerProvider | None = None
    log_provider: LoggerProvider | None = None

    def shutdown(self) -> None:
        if self.log_provider is not None:
            self.log_provider.shutdown()

        if self.trace_provider is not None:
            self.trace_provider.shutdown()


_observability_providers: ObservabilityProviders | None = None


class _InsecureTLSSession(requests.Session):
    def send(
        self, request: requests.PreparedRequest, **kwargs: Any
    ) -> requests.Response:
        # Apply the explicit OTLP opt-out before HTTPS pool selection, including
        # when Requests or the exporter supplied a CA bundle from the environment.
        kwargs["verify"] = False
        return super().send(request, **kwargs)


def configure_observability(
    *,
    enabled: bool = True,
    verify_tls: bool = True,
) -> ObservabilityProviders:
    global _observability_providers

    if not enabled:
        return ObservabilityProviders()

    if _observability_providers is not None:
        return _observability_providers

    resource = Resource.create({"service.name": "sftp-watcher"})

    span_exporter = OTLPSpanExporter(
        session=_InsecureTLSSession() if not verify_tls else None
    )
    log_exporter = OTLPLogExporter(
        session=_InsecureTLSSession() if not verify_tls else None
    )

    trace_provider = TracerProvider(resource=resource)
    trace_provider.add_span_processor(BatchSpanProcessor(span_exporter))
    trace.set_tracer_provider(trace_provider)

    log_provider = LoggerProvider(resource=resource)
    log_provider.add_log_record_processor(BatchLogRecordProcessor(log_exporter))
    set_logger_provider(log_provider)

    otel_handler = LoggingHandler(
        level=logging.INFO,
        logger_provider=log_provider,
    )

    app_logger = logging.getLogger("sftp_watcher")
    app_logger.addHandler(otel_handler)

    _observability_providers = ObservabilityProviders(
        trace_provider=trace_provider,
        log_provider=log_provider,
    )

    return _observability_providers
