"""Previewing, placing and following orders. An access token may do this too."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from twiggy.services.confirmation_service import ConfirmationService
from twiggy.services.rate_limit_service import PREVIEW_PER_USER
from twiggy.transport.auth import CurrentUser
from twiggy.transport.rate_limit import count
from twiggy_schemas.order import OrderPreviewRequest, OrderPreviewResponse

router = APIRouter(prefix="/orders")


def confirmation_service(request: Request) -> ConfirmationService:
    service: ConfirmationService = request.app.state.confirmation_service
    return service


Confirmations = Annotated[ConfirmationService, Depends(confirmation_service)]


@router.post("/preview", status_code=201)
async def preview(
    request: Request,
    user: CurrentUser,
    confirmations: Confirmations,
    body: OrderPreviewRequest | None = None,
) -> OrderPreviewResponse:
    await count(request, request.app.state.rate_limits, PREVIEW_PER_USER, str(user.id))
    return await confirmations.preview(user.id, body.cart_id if body else None)
