"""OpenTelemetry setup."""

import sys
from collections.abc import Mapping

from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
)


def _one_line(span: ReadableSpan) -> str:
    # The default spreads a span over many lines, which would break line-by-line log readers.
    return f"{span.to_json(indent=None)}\n"


def build_tracer_provider(
    env: str, endpoint: str | None = None, headers: Mapping[str, str] | None = None
) -> TracerProvider:
    """Print spans to stdout when local, and send them to `endpoint` if there is one."""
    resource = Resource.create({"service.name": "twiggy-api", "deployment.environment.name": env})
    provider = TracerProvider(resource=resource)
    if env == "local":
        exporter = ConsoleSpanExporter(out=sys.stdout, formatter=_one_line)
        provider.add_span_processor(SimpleSpanProcessor(exporter))
    if endpoint:
        # Sent in batches from a background thread, so a slow collector never delays a request.
        url = f"{endpoint.rstrip('/')}/v1/traces"
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(url, headers=headers)))
    return provider
