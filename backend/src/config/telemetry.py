from opentelemetry import propagate, trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace.propagation.tracecontext import (
    TraceContextTextMapPropagator,
)

from src.config.settings import settings


def configure_telemetry() -> tuple[TracerProvider, trace.Tracer]:
    """Configures OpenTelemetry tracing for the application."""

    resource = Resource.create(
        {"service.name": settings.OTEL_SERVICE_NAME, "deployment.environment": settings.OTEL_DEPLOYMENT_ENVIRONMENT}
    )

    provider = TracerProvider(resource=resource)
    exporter = OTLPSpanExporter()
    provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
    propagate.set_global_textmap(TraceContextTextMapPropagator())

    tracer = trace.get_tracer("leaderboard-api")

    return provider, tracer
