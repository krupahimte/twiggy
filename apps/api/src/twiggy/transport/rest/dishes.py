"""Single dishes."""

from uuid import UUID

from fastapi import APIRouter

from twiggy.transport.auth import CurrentUser
from twiggy.transport.rest.restaurants import Catalog
from twiggy_schemas.catalog import DishResponse

router = APIRouter(prefix="/dishes")


@router.get("/{dish_id}")
async def dish(dish_id: UUID, user: CurrentUser, catalog: Catalog) -> DishResponse:
    return await catalog.dish(dish_id)
