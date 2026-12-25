"""Searching restaurants, and reading one and its menu."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from twiggy.services.catalog_service import CatalogService
from twiggy.transport.auth import CurrentUser
from twiggy.transport.rest._pagination import decode, encode
from twiggy_schemas.catalog import (
    DishPage,
    MenuQuery,
    RestaurantDetail,
    RestaurantPage,
    RestaurantQuery,
)

router = APIRouter(prefix="/restaurants")


def catalog_service(request: Request) -> CatalogService:
    service: CatalogService = request.app.state.catalog_service
    return service


Catalog = Annotated[CatalogService, Depends(catalog_service)]


# Unset fields are dropped, so `description` is absent and not null when nobody asked for it.
@router.get("", response_model_exclude_unset=True)
async def search(
    query: Annotated[RestaurantQuery, Query()], user: CurrentUser, catalog: Catalog
) -> RestaurantPage:
    found = await catalog.search(user.id, query, decode(query.cursor))
    return RestaurantPage(items=found.items, next_cursor=encode(found.next), page_size=query.limit)


@router.get("/{restaurant_id}")
async def restaurant(restaurant_id: UUID, user: CurrentUser, catalog: Catalog) -> RestaurantDetail:
    return await catalog.restaurant(user.id, restaurant_id)


@router.get("/{restaurant_id}/menu")
async def menu(
    restaurant_id: UUID, query: Annotated[MenuQuery, Query()], user: CurrentUser, catalog: Catalog
) -> DishPage:
    found = await catalog.menu(restaurant_id, query, decode(query.cursor))
    return DishPage(items=found.items, next_cursor=encode(found.next), page_size=query.limit)
