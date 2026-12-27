"""Health and metrics, for whoever runs this, and a status for the web app's visitors."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from starlette.responses import PlainTextResponse

from twiggy.services.health_service import HealthService
from twiggy.telemetry.metrics import as_prometheus
from twiggy_schemas.system import HealthResponse, StatusResponse

router = APIRouter()
metrics_router = APIRouter()
status_router = APIRouter()


def health_service(request: Request) -> HealthService:
    service: HealthService = request.app.state.health_service
    return service


Health = Annotated[HealthService, Depends(health_service)]


@router.get("/health")
async def health(service: Health) -> HealthResponse:
    # Always 200, because this process works. A host that restarts whatever answers otherwise
    # would do so over and over while only Redis is down.
    return await service.check()


@status_router.get("/status")
async def status(service: Health) -> StatusResponse:
    return await service.status()


@metrics_router.get("/metrics")
async def metrics(request: Request) -> PlainTextResponse:
    text = as_prometheus(request.app.state.metrics)
    return PlainTextResponse(text, media_type="text/plain; version=0.0.4; charset=utf-8")
