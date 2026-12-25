"""Searching restaurants."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from twiggy.services.catalog_service import CatalogService
from twiggy.transport.auth import CurrentUser
from twiggy.transport.rest._pagination import decode, encode
from twiggy_schemas.catalog import RestaurantPage, RestaurantQuery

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
