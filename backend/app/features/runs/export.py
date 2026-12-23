"""Sends the allow-listed spans of `tracing.py` to an OpenTelemetry collector (spec 019)."""

import threading
from collections.abc import Iterator
from contextlib import contextmanager

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

TIMEOUT_S = 5


def provider_for(url: str) -> TracerProvider:
    provider = TracerProvider(
        resource=Resource({"service.name": "daily-briefing-codex"}),
        shutdown_on_exit=False,  # `close` does it, and does not wait forever
    )
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(url, timeout=TIMEOUT_S)))
    return provider


def close(provider: TracerProvider) -> None:
    """Send what is left, for `TIMEOUT_S` at most.

    The exporter's own limit starts again with each byte that arrives, so it bounds nothing.
    """
    sending = threading.Thread(target=provider.shutdown, daemon=True)
    sending.start()
    sending.join(TIMEOUT_S)


@contextmanager
def exported_spans(url: str | None) -> Iterator[None]:
    """Sends every span of the block, and what is left at its end. Does nothing without a URL."""
    if not url:
        yield
        return
    provider = provider_for(url)
    trace.set_tracer_provider(provider)
    try:
        yield
    finally:
        close(provider)
