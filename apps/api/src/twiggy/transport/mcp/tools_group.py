"""The tools for ordering together. They are offered only while that is switched on."""

from uuid import UUID

from twiggy.domain.group import Caller
from twiggy.services.group_service import GroupService
from twiggy.services.rate_limit_service import PLACE_PER_USER, PREVIEW_PER_USER
from twiggy.transport.mcp.tools import TOOLS, Shop, tool, within, without_address
from twiggy_schemas.group import (
    GroupCreatedResponse,
    GroupCreateRequest,
    GroupItemChangeResponse,
    GroupResponse,
)
from twiggy_schemas.order import OrderPreviewResponse, OrderProgress
from twiggy_schemas.tools import (
    GroupArguments,
    GroupItemAddArguments,
    GroupItemArguments,
    GroupItemUpdateArguments,
    GroupPlaceArguments,
)

SOLO = frozenset(TOOLS)


def _groups(shop: Shop) -> GroupService:
    assert shop.groups is not None
    return shop.groups


@tool("Start group order")
async def start_group_order(
    shop: Shop, user_id: UUID, given: GroupCreateRequest
) -> GroupCreatedResponse:
    """Start an order that several people fill together, from one restaurant.

    The user becomes the host. Give them `share_url`, so that they can send it to the others.
    """
    token, group = await _groups(shop).create(user_id, given.restaurant_id, given.max_participants)
    return GroupCreatedResponse(
        id=group.id,
        share_url=f"{shop.web_origin}/join/{token.get_secret_value()}",
        expires_at=group.expires_at,
        max_participants=min(given.max_participants, _groups(shop).most),
        host_participant_id=group.my_participant_id,
    )


@tool("View group order", reads=True)
async def view_group_order(shop: Shop, user_id: UUID, given: GroupArguments) -> GroupResponse:
    """Show who is in a group order, what each of them has chosen, and the totals."""
    return await _groups(shop).get(given.group_id, Caller(user_id=user_id))


@tool("Add to group order")
async def add_group_item(
    shop: Shop, user_id: UUID, given: GroupItemAddArguments
) -> GroupItemChangeResponse:
    """Add a dish to a group order for the user, never for someone else in the group.

    The dish is checked against the user's diet and allergens. Only the host can add a shared
    dish. It is checked against everyone in the group, and all share its price.
    """
    return await _groups(shop).add_item(
        given.group_id, Caller(user_id=user_id), given.dish_id, given.quantity, given.is_shared
    )


@tool("Change group order", repeatable=True)
async def update_group_item(
    shop: Shop, user_id: UUID, given: GroupItemUpdateArguments
) -> GroupItemChangeResponse:
    """Change how many of a dish are in a group order. Only the host can change other people's
    dishes, or whether a dish is shared.
    """
    return await _groups(shop).change_item(
        given.group_id, Caller(user_id=user_id), given.item_id, given.quantity, given.is_shared
    )


@tool("Remove from group order", destroys=True)
async def remove_group_item(shop: Shop, user_id: UUID, given: GroupItemArguments) -> GroupResponse:
    """Take a dish out of a group order. Only the host can remove other people's dishes."""
    caller = Caller(user_id=user_id)
    await _groups(shop).remove_item(given.group_id, caller, given.item_id)
    return await _groups(shop).get(given.group_id, caller)


@tool("Close group order", destroys=True, repeatable=True)
async def close_group_order(shop: Shop, user_id: UUID, given: GroupArguments) -> GroupResponse:
    """Stop everyone from changing a group order, so that the host can order it.

    This cannot be undone.
    """
    return await _groups(shop).close(given.group_id, Caller(user_id=user_id))


@tool("Preview group order")
async def preview_group_order(
    shop: Shop, user_id: UUID, given: GroupArguments
) -> OrderPreviewResponse:
    """Show what a group order would cost, without placing it. Only the host can do this.

    The preview can be placed for two minutes. Show the user the dishes and the total, and ask
    whether to go ahead.
    """
    await within(shop, PREVIEW_PER_USER, user_id)
    return await _groups(shop).preview(given.group_id, user_id)


@tool("Place group order", destroys=True, repeatable=True)
async def place_group_order(shop: Shop, user_id: UUID, given: GroupPlaceArguments) -> OrderProgress:
    """Place a previewed group order as one order of the host. This is a real order.

    Use it only after the user has seen the preview and clearly agreed. If the preview says
    `requires_budget_confirm`, ask about the total separately, and set `budget_confirmed` only if
    the user agrees to it. Calling this again with the same preview does not order twice.
    """
    await within(shop, PLACE_PER_USER, user_id)
    key = f"mcp:{given.confirmation_id}"
    order = await _groups(shop).place(
        given.group_id, user_id, given.confirmation_id, given.budget_confirmed, key
    )
    return without_address(order)


GROUP = frozenset(TOOLS) - SOLO
