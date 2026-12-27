"""What we count and time, for dashboards and alerts.

Labels only take values from short fixed lists, such as tool names. Never put an ID or anything a
user wrote into one: each new value costs storage forever, and metrics leave this server.
"""

from collections.abc import Mapping, Sequence

from opentelemetry import metrics
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import (
    HistogramDataPoint,
    InMemoryMetricReader,
    Metric,
    MetricReader,
    PeriodicExportingMetricReader,
    Sum,
)
from opentelemetry.sdk.resources import Resource

from twiggy_schemas.enums import SttProvider, ViolationType
from twiggy_schemas.errors import ErrorCode

REQUEST_SECONDS = (0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 15, 20, 30)
SYNC_SECONDS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5)

# These wait for the provider, which exists only once the app is built.
_meter = metrics.get_meter("twiggy")
requests = _meter.create_histogram(
    "twiggy.http.request.duration",
    "s",
    "Requests, without live updates, which stay open on purpose",
    explicit_bucket_boundaries_advisory=REQUEST_SECONDS,
)
tools = _meter.create_histogram(
    "twiggy.tool.duration",
    "s",
    "Tool calls by assistants",
    explicit_bucket_boundaries_advisory=REQUEST_SECONDS,
)
group_sync = _meter.create_histogram(
    "twiggy.group.sync.duration",
    "s",
    "From a change in a group until a server passes it on",
    explicit_bucket_boundaries_advisory=SYNC_SECONDS,
)
errors = _meter.create_counter("twiggy.errors", description="Refused or failed, by error code")
guardrail = _meter.create_counter(
    "twiggy.guardrail.checks", description="Checked changes, and the rule that stopped them"
)
llm_calls = _meter.create_counter(
    "twiggy.llm.calls", description="Attempts to get an answer from a language model"
)
llm_tokens = _meter.create_counter("twiggy.llm.tokens", description="Tokens in and out")
voice_confirmations = _meter.create_counter(
    "twiggy.voice.confirmations", description="What was said when a yes was needed"
)
voice_sessions = _meter.create_counter(
    "twiggy.voice.sessions", description="Voice sessions, by who turns speech into text"
)

_installed: InMemoryMetricReader | None = None


def build_meter_provider(
    env: str, readers: Sequence[MetricReader], endpoint: str | None, headers: Mapping[str, str]
) -> MeterProvider:
    resource = Resource.create({"service.name": "twiggy-api", "deployment.environment.name": env})
    readers = list(readers)
    if endpoint:
        # Pushed once a minute. A free host sleeps and has no fixed address to fetch them from.
        exporter = OTLPMetricExporter(f"{endpoint.rstrip('/')}/v1/metrics", headers=dict(headers))
        readers.append(PeriodicExportingMetricReader(exporter))
    return MeterProvider(resource=resource, metric_readers=readers)


def install_metrics(
    env: str, endpoint: str | None = None, headers: Mapping[str, str] | None = None
) -> InMemoryMetricReader:
    """Start measuring, and return where to read the numbers."""
    global _installed
    # OpenTelemetry accepts only one provider in a process. Later apps share the first one's.
    if _installed is None:
        _installed = InMemoryMetricReader()
        metrics.set_meter_provider(build_meter_provider(env, [_installed], endpoint, headers or {}))
    return _installed


def start_from_zero(primary: str, fallback: str) -> None:
    """Write down that nothing has happened yet.

    Dashboards show how much a number grew. One that appears as 1 never grew, so the first event
    after each start would stay invisible, and a host that sleeps starts often.
    """
    for code in ErrorCode:
        errors.add(0, {"code": code.value})
    for outcome in ("allowed", *ViolationType):
        guardrail.add(0, {"outcome": str(outcome)})
    for outcome in ("accepted", "false_yes", "other"):
        voice_confirmations.add(0, {"outcome": outcome})
    for provider in SttProvider:
        voice_sessions.add(0, {"stt_provider": provider.value})
    for model, role in ((primary, "first"), (fallback, "fallback")):
        llm_calls.add(0, {"model": model, "role": role, "outcome": "ok"})
        for direction in ("input", "output"):
            llm_tokens.add(0, {"model": model, "direction": direction})


def flush_metrics(timeout_ms: int) -> None:
    """Send what waits. The provider that comes with the API alone cannot, and has nothing."""
    provider = metrics.get_meter_provider()
    if isinstance(provider, MeterProvider):
        provider.force_flush(timeout_ms)


def _labels(attributes: Mapping[str, object], **more: str) -> str:
    def quoted(value: object) -> str:
        return str(value).replace("\\", r"\\").replace('"', r"\"").replace("\n", r"\n")

    pairs = [f'{name}="{quoted(value)}"' for name, value in {**attributes, **more}.items()]
    return f"{{{','.join(pairs)}}}" if pairs else ""


def _samples(metric: Metric, name: str) -> list[str]:
    lines = []
    for point in metric.data.data_points:
        about = point.attributes or {}
        if isinstance(point, HistogramDataPoint):
            so_far = 0
            bounds = [*(f"{bound:g}" for bound in point.explicit_bounds), "+Inf"]
            for bound, count in zip(bounds, point.bucket_counts, strict=True):
                so_far += count
                lines.append(f"{name}_bucket{_labels(about, le=bound)} {so_far}")
            lines.append(f"{name}_sum{_labels(about)} {point.sum}")
            lines.append(f"{name}_count{_labels(about)} {point.count}")
        elif not hasattr(point, "scale"):
            lines.append(f"{name}{_labels(about)} {point.value}")
    return lines


def as_prometheus(reader: InMemoryMetricReader) -> str:
    """Write all numbers in the Prometheus text format, under the names Grafana Cloud uses too."""
    found = reader.get_metrics_data()
    lines: list[str] = []
    for resource in found.resource_metrics if found else ():
        for scope in resource.scope_metrics:
            for metric in scope.metrics:
                name = metric.name.replace(".", "_")
                name += {"s": "_seconds"}.get(metric.unit or "", "")
                counts = isinstance(metric.data, Sum)
                name += "_total" if counts else ""
                lines.append(f"# HELP {name} {metric.description}")
                lines.append(f"# TYPE {name} {'counter' if counts else 'histogram'}")
                lines += _samples(metric, name)
    return "\n".join(lines) + "\n"
