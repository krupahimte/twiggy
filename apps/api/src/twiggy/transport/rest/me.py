"""The signed-in user."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from twiggy.services.memory_service import MemoryService
from twiggy.services.profile_service import ProfileService
from twiggy.transport.auth import CookieUser, CurrentUser
from twiggy_schemas.user import (
    MemoriesPurgedResponse,
    MeResponse,
    ProfilePatchRequest,
    ProfileResponse,
)

router = APIRouter(prefix="/me")


def profile_service(request: Request) -> ProfileService:
    service: ProfileService = request.app.state.profile_service
    return service


def memory_service(request: Request) -> MemoryService:
    service: MemoryService = request.app.state.memory_service
    return service


Profiles = Annotated[ProfileService, Depends(profile_service)]


@router.get("")
async def me(user: CurrentUser, profiles: Profiles) -> MeResponse:
    return await profiles.me(user.id)


# Not with an access token: a tool misled by a restaurant's text could remove an allergen.
@router.patch("/profile")
async def update_profile(
    body: ProfilePatchRequest, user: CookieUser, profiles: Profiles
) -> ProfileResponse:
    return await profiles.update(user.id, body)


@router.delete("/memories")
async def purge_memories(
    user: CookieUser, memory: Annotated[MemoryService, Depends(memory_service)]
) -> MemoriesPurgedResponse:
    return MemoriesPurgedResponse(forgotten=await memory.purge(user.id))
