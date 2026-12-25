"""Cart changes over a real login as the limited role."""

import asyncio
from collections.abc import Awaitable, Callable
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy import update

from tests.catalog import dish, new_id, restaurant, store
from tests.helpers import Factory, as_app
from tests.test_guardrail_log import records
from twiggy.db.models import Dish, Profile, Restaurant, User
from twiggy.db.session import create_owner_engine, user_session
from twiggy.domain.errors import (
    AllergenBlockError,
    CartItemNotFoundError,
    DishNotFoundError,
    DishSoldOutError,
    ProfileRequiredError,
    QuantityTooHighError,
    RestaurantClosedError,
    RestaurantMismatchError,
)
from twiggy.repositories.cart_repo import CartRepo
from twiggy.repositories.guardrail_log_repo import GuardrailLogRepo
from twiggy.repositories.profile_repo import ProfileRepo
from twiggy.services.cart_service import CartService
from twiggy.services.guardrail_service import GuardrailService

pytestmark = pytest.mark.usefixtures("app_login")


class Kitchen:
    """Two restaurants, and users who order from them."""

    def __init__(self, factory: Factory) -> None:
        self.factory = factory
        self.carts = CartService(CartRepo(factory), GuardrailService(GuardrailLogRepo(factory)))
        self.profiles = ProfileRepo(factory, SecretStr("key"))

    async def user(self, diet: str = "nonveg", allergens: tuple[str, ...] = ()) -> UUID:
        user = User(email=f"{uuid4()}@x.in", password_hash="h")
        async with self.factory.begin() as session:
            session.add(user)
        await self.eats(user.id, diet, *allergens)
        return user.id

    async def eats(self, user_id: UUID, diet: str, *allergens: str) -> None:
        await self.profiles.save(
            user_id, {"city": "Pune", "diet": diet, "allergens": list(allergens)}
        )

    async def quantities(self, user_id: UUID) -> dict[str, int]:
        items = (await self.carts.get(user_id)).cart.items
        return {item.dish_name: item.quantity for item in items}


def run(work: Callable[[Kitchen], Awaitable[None]]) -> None:
    as_app(lambda factory: work(Kitchen(factory)))


def menu(**dishes: dict[str, Any]) -> dict[str, UUID]:
    """Store one open restaurant and return the ID of each dish."""
    place = restaurant("Here", "Pune")
    rows = {name: dish(place["id"], name, **changes) for name, changes in dishes.items()}
    store([place], list(rows.values()))
    return {name: new_id(row) for name, row in rows.items()} | {"place": new_id(place)}


async def owner(statement: Any) -> None:
    engine = create_owner_engine()
    async with engine.begin() as conn:
        await conn.execute(statement)
    await engine.dispose()


def test_adding_changing_and_removing() -> None:
    ids = menu(idli={"price_paise": 5000}, vada={"price_paise": 7000})

    async def work(kitchen: Kitchen) -> None:
        carts, me = kitchen.carts, await kitchen.user()
        empty = (await carts.get(me)).cart
        assert (empty.restaurant_id, empty.items, empty.subtotal_paise) == (None, [], 0)
        assert (await carts.get(me)).cart == empty

        await carts.add(me, ids["idli"], 2)
        # The same dish again adds up in one line.
        await carts.add(me, ids["idli"], 1)
        cart = (await carts.add(me, ids["vada"], 1)).cart
        assert (cart.id, cart.restaurant_id) == (empty.id, ids["place"])
        assert [(i.dish_name, i.quantity, i.price_paise) for i in cart.items] == [
            ("idli", 3, 5000),
            ("vada", 1, 7000),
        ]
        assert cart.subtotal_paise == 22000
        assert cart.updated_at > empty.updated_at

        idli, vada = cart.items
        assert (await carts.change(me, idli.id, 1)).cart.subtotal_paise == 12000
        await carts.remove(me, idli.id)
        with pytest.raises(CartItemNotFoundError):
            await carts.remove(me, idli.id)
        with pytest.raises(CartItemNotFoundError):
            await carts.change(me, idli.id, 1)
        assert await kitchen.quantities(me) == {"vada": 1}
        await carts.clear(me)
        await carts.clear(me)
        cleared = (await carts.get(me)).cart
        assert (cleared.id, cleared.restaurant_id, cleared.items) == (empty.id, None, [])

    run(work)


def test_fifty_of_a_dish_is_the_most() -> None:
    ids = menu(idli={})

    async def work(kitchen: Kitchen) -> None:
        me = await kitchen.user()
        await kitchen.carts.add(me, ids["idli"], 49)
        with pytest.raises(QuantityTooHighError):
            await kitchen.carts.add(me, ids["idli"], 2)
        assert await kitchen.quantities(me) == {"idli": 49}
        await kitchen.carts.add(me, ids["idli"], 1)
        assert await kitchen.quantities(me) == {"idli": 50}

    run(work)


def test_one_restaurant_at_a_time() -> None:
    here, there = menu(idli={}), menu(momo={})

    async def work(kitchen: Kitchen) -> None:
        me = await kitchen.user()
        cart = (await kitchen.carts.add(me, here["idli"], 1)).cart
        with pytest.raises(RestaurantMismatchError):
            await kitchen.carts.add(me, there["momo"], 1)
        assert await kitchen.quantities(me) == {"idli": 1}
        # Removing the last dish frees the cart as well as clearing it.
        await kitchen.carts.remove(me, cart.items[0].id)
        cart = (await kitchen.carts.add(me, there["momo"], 1)).cart
        assert cart.restaurant_id == there["place"]

    run(work)


def test_closed_and_sold_out_are_read_fresh() -> None:
    ids = menu(idli={}, vada={"is_available": False})

    async def work(kitchen: Kitchen) -> None:
        me = await kitchen.user()
        with pytest.raises(DishNotFoundError):
            await kitchen.carts.add(me, uuid4(), 1)
        with pytest.raises(DishSoldOutError):
            await kitchen.carts.add(me, ids["vada"], 1)
        item = (await kitchen.carts.add(me, ids["idli"], 1)).cart.items[0]
        await owner(update(Restaurant).where(Restaurant.id == ids["place"]).values(is_open=False))
        with pytest.raises(RestaurantClosedError):
            await kitchen.carts.add(me, ids["idli"], 1)
        with pytest.raises(RestaurantClosedError):
            await kitchen.carts.change(me, item.id, 2)
        assert await kitchen.quantities(me) == {"idli": 1}
        await kitchen.carts.remove(me, item.id)

    run(work)


def test_a_new_allergy_or_ingredient_blocks_more_but_not_removal() -> None:
    ids = menu(satay={"allergens": ["peanut"]}, idli={})

    async def work(kitchen: Kitchen) -> None:
        me = await kitchen.user()
        cart = (await kitchen.carts.add(me, ids["satay"], 3)).cart
        cart = (await kitchen.carts.add(me, ids["idli"], 1)).cart
        satay, idli = cart.items
        await kitchen.eats(me, "nonveg", "peanut", "soy")
        for quantity in (1, 3, 4):
            with pytest.raises(AllergenBlockError):
                await kitchen.carts.change(me, satay.id, quantity)
        await kitchen.carts.change(me, idli.id, 2)
        await owner(update(Dish).where(Dish.id == ids["idli"]).values(allergens=["soy"]))
        with pytest.raises(AllergenBlockError):
            await kitchen.carts.add(me, ids["idli"], 1)
        await kitchen.carts.remove(me, satay.id)
        await kitchen.carts.clear(me)
        assert await kitchen.quantities(me) == {}

    run(work)


def test_blocks_are_recorded_and_change_nothing() -> None:
    ids = menu(satay={"allergens": ["peanut"]}, idli={})

    async def work(kitchen: Kitchen) -> None:
        me = await kitchen.user("veg", ("peanut",))
        item = (await kitchen.carts.add(me, ids["idli"], 1)).cart.items[0]
        with pytest.raises(AllergenBlockError):
            await kitchen.carts.add(me, ids["satay"], 2)
        await kitchen.eats(me, "jain")
        with pytest.raises(Exception, match="diet"):
            await kitchen.carts.change(me, item.id, 5)
        assert await kitchen.quantities(me) == {"idli": 1}
        found = [(r["tool"], r["violation_type"], r["payload"]["input"]) for r in await records(me)]
        assert found == [
            ("add_to_cart", "allergen", {"dish_id": str(ids["satay"]), "quantity": 2}),
            ("update_cart_item", "diet", {"item_id": str(item.id), "quantity": 5}),
        ]

    run(work)


def test_no_profile_means_no_dish() -> None:
    ids = menu(idli={})

    async def work(kitchen: Kitchen) -> None:
        user = User(email=f"{uuid4()}@x.in", password_hash="h")
        async with kitchen.factory.begin() as session:
            session.add(user)
        with pytest.raises(ProfileRequiredError):
            await kitchen.carts.add(user.id, ids["idli"], 1)
        assert await kitchen.quantities(user.id) == {}
        assert [r["violation_type"] for r in await records(user.id)] == ["other"]

    run(work)


def test_simultaneous_changes_do_not_break_the_rules() -> None:
    here, there = menu(idli={}), menu(momo={})

    async def work(kitchen: Kitchen) -> None:
        me = await kitchen.user()
        # No cart exists yet, which is the hardest moment to lock one.
        results = await asyncio.gather(
            *(kitchen.carts.add(me, d, 1) for d in (here["idli"], there["momo"]) * 4),
            return_exceptions=True,
        )
        blocked = [r for r in results if isinstance(r, RestaurantMismatchError)]
        assert len(blocked) == 4
        assert list((await kitchen.quantities(me)).values()) == [4]

        await kitchen.carts.clear(me)
        results = await asyncio.gather(
            *(kitchen.carts.add(me, here["idli"], 20) for _ in range(4)), return_exceptions=True
        )
        assert sum(isinstance(r, QuantityTooHighError) for r in results) == 2
        assert await kitchen.quantities(me) == {"idli": 40}

    run(work)


def test_an_allergy_being_saved_is_waited_for() -> None:
    ids = menu(satay={"allergens": ["peanut"]})

    async def work(kitchen: Kitchen) -> None:
        me = await kitchen.user()
        async with user_session(kitchen.factory, me) as session:
            await session.execute(update(Profile).values(allergens=["peanut"]))
            adding = asyncio.create_task(kitchen.carts.add(me, ids["satay"], 1))
            await asyncio.sleep(0.3)
            assert not adding.done()
        with pytest.raises(AllergenBlockError):
            await adding

    run(work)


def test_users_do_not_reach_each_others_carts() -> None:
    ids = menu(idli={})

    async def work(kitchen: Kitchen) -> None:
        alice, bob = await kitchen.user(), await kitchen.user()
        item = (await kitchen.carts.add(alice, ids["idli"], 2)).cart.items[0]
        await kitchen.carts.add(bob, ids["idli"], 1)
        with pytest.raises(CartItemNotFoundError):
            await kitchen.carts.change(bob, item.id, 9)
        with pytest.raises(CartItemNotFoundError):
            await kitchen.carts.remove(bob, item.id)
        await kitchen.carts.clear(bob)
        assert await kitchen.quantities(alice) == {"idli": 2}

    run(work)


def test_budget_warning_does_not_block() -> None:
    ids = menu(feast={"price_paise": 100_000}, water={"price_paise": 1, "rating": Decimal("1")})

    async def work(kitchen: Kitchen) -> None:
        me = await kitchen.user()
        assert not (await kitchen.carts.add(me, ids["feast"], 2)).over_budget
        assert (await kitchen.carts.add(me, ids["water"], 1)).over_budget
        assert (await kitchen.carts.get(me)).over_budget
        assert await records(me) == []

    run(work)
