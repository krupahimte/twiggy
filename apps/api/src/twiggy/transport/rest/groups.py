"""Ordering together. A guest's cookie opens these routes and no others."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request
from starlette.responses import Response

from twiggy.services.group_service import GroupService, hash_share_token
from twiggy.services.rate_limit_service import (
    INVITE_PER_IP,
    JOIN_PER_LINK,
    PLACE_PER_USER,
    PREVIEW_PER_USER,
)
from twiggy.transport.auth import Auth, CurrentUser, authenticated_user
from twiggy.transport.cookies import SESSION_COOKIE
from twiggy.transport.csrf import has_bearer
from twiggy.transport.guest import GroupCaller, GuestCookies
from twiggy.transport.rate_limit import caller_address, count
from twiggy.transport.rest._pagination import decode, encode
from twiggy.transport.rest.orders import IdempotencyKey
from twiggy_schemas.catalog import DishPage, MenuQuery
from twiggy_schemas.group import (
    GroupCreatedResponse,
    GroupCreateRequest,
    GroupInviteResponse,
    GroupItemAddRequest,
    GroupItemChangeResponse,
    GroupItemPatchRequest,
    GroupJoinRequest,
    GroupJoinResponse,
    GroupResponse,
)
from twiggy_schemas.order import OrderDetail, OrderPlaceRequest, OrderPreviewResponse

router = APIRouter(prefix="/groups")


def group_service(request: Request) -> GroupService:
    service: GroupService = request.app.state.group_service
    return service


Groups = Annotated[GroupService, Depends(group_service)]


@router.post("", status_code=201)
async def create(
    request: Request, body: GroupCreateRequest, user: CurrentUser, groups: Groups
) -> GroupCreatedResponse:
    token, group = await groups.create(user.id, body.restaurant_id, body.max_participants)
    return GroupCreatedResponse(
        id=group.id,
        share_url=f"{request.app.state.web_origin}/join/{token.get_secret_value()}",
        expires_at=group.expires_at,
        max_participants=min(body.max_participants, groups.most),
        host_participant_id=group.my_participant_id,
    )


@router.get("/by-token/{share_token}")
async def invite(
    request: Request, groups: Groups, share_token: Annotated[str, Path(max_length=128)]
) -> GroupInviteResponse:
    address = caller_address(request, request.app.state.proxy_secret)
    await count(request, request.app.state.rate_limits, INVITE_PER_IP, address)
    return await groups.invite(share_token)


@router.get("/{group_id}")
async def group(group_id: UUID, caller: GroupCaller, groups: Groups) -> GroupResponse:
    return await groups.get(group_id, caller)


@router.get("/{group_id}/menu")
async def menu(
    group_id: UUID, query: Annotated[MenuQuery, Query()], caller: GroupCaller, groups: Groups
) -> DishPage:
    """The menu of the group's restaurant. Guests may not read any other."""
    restaurant_id = await groups.restaurant_id(group_id, caller)
    found = await groups.catalog.menu(restaurant_id, query, decode(query.cursor))
    return DishPage(items=found.items, next_cursor=encode(found.next), page_size=query.limit)


@router.post("/{group_id}/join", status_code=201)
async def join(
    request: Request,
    response: Response,
    group_id: UUID,
    body: GroupJoinRequest,
    auth: Auth,
    groups: Groups,
) -> GroupJoinResponse:
    link = hash_share_token(body.share_token)
    await count(request, request.app.state.rate_limits, JOIN_PER_LINK, link)
    signed_in = has_bearer(request) or SESSION_COOKIE in request.cookies
    user = await authenticated_user(request, auth) if signed_in else None
    me, until = await groups.join(group_id, user.id if user else None, body)
    if user is None:
        guests: GuestCookies = request.app.state.guest_cookies
        guests.give(response, group_id, me.id, until)
    return GroupJoinResponse(participant_id=me.id, is_guest=user is None)


@router.post("/{group_id}/items", status_code=201)
async def add_item(
    group_id: UUID, body: GroupItemAddRequest, caller: GroupCaller, groups: Groups
) -> GroupItemChangeResponse:
    return await groups.add_item(group_id, caller, body.dish_id, body.quantity, body.is_shared)


@router.patch("/{group_id}/items/{item_id}")
async def change_item(
    group_id: UUID, item_id: UUID, body: GroupItemPatchRequest, caller: GroupCaller, groups: Groups
) -> GroupItemChangeResponse:
    return await groups.change_item(group_id, caller, item_id, body.quantity, body.is_shared)


@router.delete("/{group_id}/items/{item_id}", status_code=204)
async def remove_item(group_id: UUID, item_id: UUID, caller: GroupCaller, groups: Groups) -> None:
    await groups.remove_item(group_id, caller, item_id)


@router.post("/{group_id}/close")
async def close(group_id: UUID, caller: GroupCaller, groups: Groups) -> GroupResponse:
    return await groups.close(group_id, caller)


@router.post("/{group_id}/revoke-link", status_code=204)
async def revoke_link(group_id: UUID, caller: GroupCaller, groups: Groups) -> None:
    await groups.revoke_link(group_id, caller)


@router.post("/{group_id}/preview", status_code=201)
async def preview(
    request: Request, group_id: UUID, user: CurrentUser, groups: Groups
) -> OrderPreviewResponse:
    await count(request, request.app.state.rate_limits, PREVIEW_PER_USER, str(user.id))
    return await groups.preview(group_id, user.id)


@router.post("/{group_id}/place", status_code=201)
async def place(
    request: Request,
    group_id: UUID,
    body: OrderPlaceRequest,
    user: CurrentUser,
    groups: Groups,
    key: IdempotencyKey,
) -> OrderDetail:
    await count(request, request.app.state.rate_limits, PLACE_PER_USER, str(user.id))
    return await groups.place(group_id, user.id, body.confirmation_id, body.budget_confirmed, key)
