"""Showing an order before it is placed. The answer is a confirmation, good for two minutes."""

from uuid import UUID

from pydantic import JsonValue

from twiggy.domain.cart import Offer
from twiggy.domain.catalog import Point, distance_km, eta_minutes
from twiggy.domain.errors import (
    AddressRequiredError,
    CartEmptyError,
    CartNotFoundError,
    ConfirmationConsumedError,
    ConfirmationExpiredError,
    ConfirmationForeignError,
    ConfirmationInvalidError,
    ConfirmationScopeError,
)
from twiggy.domain.order import Home, LockedConfirmation, Preview, Snapshot, Ticket
from twiggy.repositories.checkout_repo import CheckoutRepo
from twiggy.repositories.confirmation_ticket_repo import ConfirmationTicketRepo
from twiggy.services.guardrail_service import BUDGET_CAP_PAISE, GuardrailService, over_budget
from twiggy_schemas.enums import ConfirmationScope
from twiggy_schemas.order import OrderPreviewResponse

# Nothing records where users live yet, and every order needs an estimate.
ASSUMED_KM = 5.0


def _eta(offers: list[Offer], place: Point, home: Home) -> int:
    """Dishes cook at the same time, so the slowest one counts."""
    km = ASSUMED_KM
    if home.lat is not None and home.lng is not None:
        km = distance_km(place, Point(home.lat, home.lng))
    return eta_minutes(max(offer.dish.prep_time_min for offer in offers), km)


class ConfirmationService:
    def __init__(
        self, checkouts: CheckoutRepo, tickets: ConfirmationTicketRepo, guardrail: GuardrailService
    ) -> None:
        self.checkouts = checkouts
        self.tickets = tickets
        self.guardrail = guardrail

    async def preview(self, user_id: UUID, cart_id: UUID | None = None) -> OrderPreviewResponse:
        """Check the whole cart again and offer it for confirmation.

        An unchanged cart gives the same confirmation until that one expires.
        """
        given: dict[str, JsonValue] = {"cart_id": str(cart_id) if cart_id else None}
        async with (
            self.guardrail.watch(user_id, "preview_order", given) as guard,
            self.checkouts.start(user_id) as checkout,
        ):
            cart = await checkout.cart()
            if cart_id and (cart is None or cart.before.id != cart_id):
                raise CartNotFoundError
            if cart is None or cart.before.restaurant_id is None:
                raise CartEmptyError
            offers = await cart.offers()
            guard.whole_cart(await cart.eater(), offers, cart.before)
            home = await checkout.home()
            if home.address_enc is None:
                raise AddressRequiredError
            restaurant, lat, lng = await checkout.restaurant(cart.before.restaurant_id)
            confirmation = await checkout.confirmations.open(
                Preview(
                    snapshot=Snapshot.of(cart.before, restaurant),
                    eta_minutes=_eta(offers, Point(lat, lng), home),
                )
            )
        # After the commit, so a ticket never exists without its record.
        ticket = Ticket(user_id=user_id, scope=ConfirmationScope.SOLO)
        await self.tickets.put(confirmation.id, ticket, confirmation.expires_at)
        shown = Preview.model_validate(confirmation.cart_snapshot)
        return OrderPreviewResponse(
            confirmation_id=confirmation.id,
            expires_at=confirmation.expires_at,
            total_paise=shown.snapshot.total_paise,
            restaurant=shown.snapshot.restaurant,
            items=shown.snapshot.items,
            eta_minutes=shown.eta_minutes,
            requires_budget_confirm=over_budget(shown.snapshot.total_paise),
            budget_cap_paise=BUDGET_CAP_PAISE,
        )

    async def ticket(self, user_id: UUID, confirmation_id: UUID) -> Ticket | None:
        """Look up a ticket in Redis. None if it is used, too old, lost or never existed."""
        ticket = await self.tickets.get(confirmation_id)
        # Only Redis can tell: Postgres hides other people's confirmations.
        if ticket and ticket.user_id != user_id:
            raise ConfirmationForeignError
        return ticket

    def redeem(self, found: LockedConfirmation | None, ticket: Ticket | None) -> Preview:
        """Return what was agreed to, or raise why it cannot be ordered any more."""
        if found is None:
            raise ConfirmationInvalidError
        if found.confirmation.consumed_at:
            raise ConfirmationConsumedError
        if found.confirmation.scope is not ConfirmationScope.SOLO:
            raise ConfirmationScopeError
        if ticket is None or found.expired:
            raise ConfirmationExpiredError
        return Preview.model_validate(found.confirmation.cart_snapshot)

    async def close(self, confirmation_id: UUID) -> None:
        await self.tickets.drop(confirmation_id)
