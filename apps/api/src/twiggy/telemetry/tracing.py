"""OpenTelemetry setup."""

import sys

from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import ConsoleSpanExporter, SimpleSpanProcessor


def _one_line(span: ReadableSpan) -> str:
    # The default spreads a span over many lines, which would break line-by-line log readers.
    return f"{span.to_json(indent=None)}\n"


def build_tracer_provider(env: str) -> TracerProvider:
    """Print spans to stdout when local. Elsewhere spans are created but not exported yet."""
    resource = Resource.create({"service.name": "twiggy-api", "deployment.environment.name": env})
    provider = TracerProvider(resource=resource)
    if env == "local":
        exporter = ConsoleSpanExporter(out=sys.stdout, formatter=_one_line)
        provider.add_span_processor(SimpleSpanProcessor(exporter))
    return provider
