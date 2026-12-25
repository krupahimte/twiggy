"""Build the API. Run it with: uvicorn twiggy.main:create_app --factory"""

from fastapi import FastAPI

from twiggy.config import Settings
from twiggy.telemetry.logging import configure_logging
from twiggy.transport.request_id import RequestIdMiddleware


def create_app() -> RequestIdMiddleware:
    settings = Settings()
    configure_logging(settings.log_level)
    app = FastAPI(title="Twiggy", docs_url=None, redoc_url=None, openapi_url=None)
    # Wrapped from outside: middleware added to the app does not see its 500 responses.
    return RequestIdMiddleware(app)
