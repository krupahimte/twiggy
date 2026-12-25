"""The signed-in user."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from twiggy.services.profile_service import ProfileService
from twiggy.transport.auth import CurrentUser
from twiggy_schemas.user import MeResponse

router = APIRouter(prefix="/me")


def profile_service(request: Request) -> ProfileService:
    service: ProfileService = request.app.state.profile_service
    return service


Profiles = Annotated[ProfileService, Depends(profile_service)]


@router.get("")
async def me(user: CurrentUser, profiles: Profiles) -> MeResponse:
    return await profiles.me(user.id)
