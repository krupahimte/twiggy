"""The tools an assistant can use. Each one only calls a service.

A tool is a function. Its name, its description and the models of its arguments and answer all
become part of what assistants see, so there is no schema to write.
"""

import asyncio
import inspect
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from time import perf_counter
from typing import Any
from uuid import UUID

from mcp_types import CallToolResult, TextContent, ToolAnnotations
from mcp_types import Tool as Listing
from pydantic import BaseModel, TypeAdapter, ValidationError

from twiggy.domain.errors import RateLimitError
from twiggy.domain.rate_limit import Limit
from twiggy.services.cart_service import CartService
from twiggy.services.catalog_service import CatalogService
from twiggy.services.confirmation_service import ConfirmationService
from twiggy.services.group_service import GroupService
from twiggy.services.order_service import OrderService
from twiggy.services.rate_limit_service import (
    PLACE_PER_USER,
    PREVIEW_PER_USER,
    RateLimitService,
)
from twiggy.telemetry import metrics
from twiggy.transport.mcp.errors import bad_arguments, failure
from twiggy.transport.rest._pagination import decode, encode
from twiggy_schemas.cart import CartItemAddRequest, CartResponse
from twiggy_schemas.catalog import DishPage, MenuQuery, RestaurantPage, RestaurantQuery
from twiggy_schemas.common import Model, Request
from twiggy_schemas.errors import ToolErrorResponse
from twiggy_schemas.order import (
    OrderPlaceRequest,
    OrderPreviewRequest,
    OrderPreviewResponse,
    OrderProgress,
)
from twiggy_schemas.tools import (
    CartItemArguments,
    CartItemUpdateArguments,
    MenuArguments,
    NoArguments,
    OrderArguments,
    OrderCancelArguments,
)


@dataclass(frozen=True)
class Shop:
    """The services behind the tools, the same ones that REST uses."""

    catalog: CatalogService
    carts: CartService
    confirmations: ConfirmationService
    orders: OrderService
    limits: RateLimitService
    # None if ordering together is switched off.
    groups: GroupService | None
    web_origin: str


type Run[A: Request, R: Model] = Callable[[Shop, UUID, A], Awaitable[R]]


def _as_data(answer: BaseModel) -> str:
    """Mark the answer as outside text. Without < and >, nothing in it can end the mark early."""
    # Unset fields are dropped, so `description` is absent when nobody asked for it.
    json = answer.model_dump_json(exclude_unset=True)
    return f"<data>{json.replace('<', r'\u003c').replace('>', r'\u003e')}</data>"


@dataclass(frozen=True)
class Tool:
    name: str
    about: str
    takes: type[Request]
    gives: type[Model]
    run: Run[Any, Model]
    hints: ToolAnnotations
    seconds: float

    def listing(self) -> Listing:
        either: Any = self.gives | ToolErrorResponse
        output = TypeAdapter(either).json_schema(mode="serialization")
        return Listing(
            name=self.name,
            title=self.hints.title,
            description=self.about,
            input_schema=self.takes.model_json_schema(),
            # The protocol wants the type at the top as well, where Pydantic only lists the options.
            output_schema={"type": "object"} | output,
            annotations=self.hints,
        )

    async def call(self, shop: Shop, user_id: UUID, given: dict[str, Any]) -> CallToolResult:
        start = perf_counter()
        result = await self._call(shop, user_id, given)
        outcome = "ok"
        if result.is_error and result.structured_content:
            outcome = result.structured_content["error"]["code"]
        metrics.tools.record(perf_counter() - start, {"tool": self.name, "outcome": outcome})
        return result

    async def _call(self, shop: Shop, user_id: UUID, given: dict[str, Any]) -> CallToolResult:
        try:
            arguments = self.takes.model_validate(given)
        except ValidationError as exc:
            return bad_arguments(exc)
        try:
            async with asyncio.timeout(self.seconds):
                answer = await self.run(shop, user_id, arguments)
        except Exception as exc:
            return failure(exc)
        return CallToolResult(
            content=[TextContent(type="text", text=_as_data(answer))],
            structured_content=answer.model_dump(mode="json", exclude_unset=True),
        )


TOOLS: dict[str, Tool] = {}


def tool[A: Request, R: Model](
    title: str,
    *,
    reads: bool = False,
    destroys: bool = False,
    repeatable: bool = False,
    seconds: float = 15,
) -> Callable[[Run[A, R]], Run[A, R]]:
    """Offer a function as a tool. The flags only help apps decide when to ask the user."""

    def add(run: Run[A, R]) -> Run[A, R]:
        name, kinds = run.__name__, inspect.get_annotations(run)
        TOOLS[name] = Tool(
            name=name,
            about=inspect.getdoc(run) or "",
            takes=kinds["given"],
            gives=kinds["return"],
            run=run,
            hints=ToolAnnotations(
                title=title,
                read_only_hint=reads,
                destructive_hint=destroys,
                idempotent_hint=reads or repeatable,
                open_world_hint=False,
            ),
            seconds=seconds,
        )
        return run

    return add


async def within(shop: Shop, limit: Limit, user_id: UUID) -> None:
    usage = await shop.limits.use(limit, str(user_id))
    if not usage.allowed:
        # An assistant does not see the headers that say this over REST.
        raise RateLimitError({"retry_after_seconds": usage.retry_after})


@tool("Search restaurants", reads=True, seconds=20)
async def search_restaurants(shop: Shop, user_id: UUID, given: RestaurantQuery) -> RestaurantPage:
    """Find restaurants in a city, best rated first.

    Only open restaurants are listed unless `is_open` is false. If `next_cursor` is not null, pass
    it as `cursor` to get more.
    """
    found = await shop.catalog.search(user_id, given, decode(given.cursor))
    return RestaurantPage(items=found.items, next_cursor=encode(found.next), page_size=given.limit)


@tool("Get menu", reads=True)
async def get_menu(shop: Shop, user_id: UUID, given: MenuArguments) -> DishPage:
    """List a restaurant's dishes with price, diet and allergens.

    `max_price_paise` is in paise, so 300 rupees are 30000. If `next_cursor` is not null, pass it
    as `cursor` to get more.
    """
    # Without the ID, or the service would take it for a filter and skip its cache.
    query = MenuQuery.model_validate(given.model_dump(exclude={"restaurant_id"}))
    found = await shop.catalog.menu(given.restaurant_id, query, decode(given.cursor))
    return DishPage(items=found.items, next_cursor=encode(found.next), page_size=given.limit)


@tool("View cart", reads=True)
async def view_cart(shop: Shop, user_id: UUID, given: NoArguments) -> CartResponse:
    """Show the user's cart. The `id` of an item is needed to change or remove it."""
    return (await shop.carts.get(user_id)).cart


@tool("Add to cart")
async def add_to_cart(shop: Shop, user_id: UUID, given: CartItemAddRequest) -> CartResponse:
    """Add a dish to the user's cart, or more of one that is already in it.

    Every dish is checked against the user's diet and allergens. A cart holds dishes from one
    restaurant only.
    """
    return (await shop.carts.add(user_id, given.dish_id, given.quantity)).cart


@tool("Change quantity", repeatable=True)
async def update_cart_item(
    shop: Shop, user_id: UUID, given: CartItemUpdateArguments
) -> CartResponse:
    """Set how many of a dish are in the cart. `item_id` is the item's `id` in the cart."""
    return (await shop.carts.change(user_id, given.item_id, given.quantity)).cart


@tool("Remove from cart", destroys=True)
async def remove_from_cart(shop: Shop, user_id: UUID, given: CartItemArguments) -> CartResponse:
    """Take a dish out of the cart. `item_id` is the item's `id` in the cart."""
    await shop.carts.remove(user_id, given.item_id)
    return (await shop.carts.get(user_id)).cart


@tool("Preview order")
async def preview_order(
    shop: Shop, user_id: UUID, given: OrderPreviewRequest
) -> OrderPreviewResponse:
    """Show what an order of the current cart would cost, without placing it.

    The preview can be placed for two minutes. Show the user the dishes and the total, and ask
    whether to go ahead.
    """
    await within(shop, PREVIEW_PER_USER, user_id)
    return await shop.confirmations.preview(user_id, given.cart_id)


@tool("Place order", destroys=True, repeatable=True)
async def place_order(shop: Shop, user_id: UUID, given: OrderPlaceRequest) -> OrderProgress:
    """Place a previewed order. This is a real order.

    Use it only after the user has seen the preview and clearly agreed. If the preview says
    `requires_budget_confirm`, ask about the total separately, and set `budget_confirmed` only if
    the user agrees to it. Calling this again with the same preview does not order twice.
    """
    await within(shop, PLACE_PER_USER, user_id)
    # A preview is good for one order, so its ID already tells a retry from a new order.
    key = f"mcp:{given.confirmation_id}"
    order = await shop.orders.place(user_id, given.confirmation_id, given.budget_confirmed, key)
    return without_address(order)


@tool("Track order", reads=True)
async def track_order(shop: Shop, user_id: UUID, given: OrderArguments) -> OrderProgress:
    """Show the status of an order, its history and the estimated delivery time."""
    return without_address(await shop.orders.get(user_id, given.order_id))


@tool("Cancel order", destroys=True)
async def cancel_order(shop: Shop, user_id: UUID, given: OrderCancelArguments) -> OrderProgress:
    """Cancel an order. This works only until the restaurant starts cooking."""
    return without_address(await shop.orders.cancel(user_id, given.order_id, given.reason))


def without_address(order: OrderProgress) -> OrderProgress:
    # What a tool returns goes to the company behind the assistant.
    return OrderProgress.model_validate(order.model_dump(include=set(OrderProgress.model_fields)))
