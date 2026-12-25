"""Build the API. Run it with: uvicorn twiggy.main:create_app --factory"""

from fastapi import FastAPI
from opentelemetry import trace

from twiggy.config import Settings
from twiggy.telemetry.logging import configure_logging
from twiggy.telemetry.tracing import build_tracer_provider
from twiggy.transport.cookies import CookieMiddleware
from twiggy.transport.errors import add_error_handlers
from twiggy.transport.request_id import RequestIdMiddleware


def create_app() -> RequestIdMiddleware:
    settings = Settings()
    configure_logging(settings.log_level)
    trace.set_tracer_provider(
        build_tracer_provider(
            settings.twiggy_env, settings.otel_exporter_otlp_endpoint, settings.otlp_headers()
        )
    )
    app = FastAPI(
        title="Twiggy",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        # A redirect would name this server's own address, which the browser must not see.
        redirect_slashes=False,
        # The built-in tracing records full URLs, and a group invite URL contains the share token.
        telemetry={"tracing": False, "metrics": False, "logs": False, "auto_configure": False},
    )
    add_error_handlers(app)
    app.add_middleware(
        CookieMiddleware,
        secret=settings.session_secret,
        secure=settings.twiggy_env != "local",
    )
    # Wrapped from outside: middleware added to the app does not see its 500 responses.
    return RequestIdMiddleware(app)
