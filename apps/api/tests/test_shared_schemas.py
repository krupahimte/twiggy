"""The shared models accept and reject what the API promises, and match the tables."""

import json
import re
import types
from datetime import datetime
from enum import EnumType
from typing import Any, get_args
from uuid import UUID

import pytest
from pydantic import BaseModel, TypeAdapter, ValidationError
from sqlalchemy import CheckConstraint, inspect

from twiggy.db.models import Base
from twiggy_schemas import entities, enums
from twiggy_schemas.cart import CartItemAddRequest
from twiggy_schemas.catalog import MenuQuery, RestaurantQuery
from twiggy_schemas.common import Allergen, Diet, FreeText, Name, PageQuery, Request, Timestamp
from twiggy_schemas.export import openapi
from twiggy_schemas.group import GroupCreateRequest, GroupItemPatchRequest, GroupJoinRequest
from twiggy_schemas.order import OrderPlaceRequest
from twiggy_schemas.user import LoginRequest, MeResponse, ProfilePatchRequest, SignupRequest

ID = "01890a5d-ac96-774b-bcce-b302099a8057"
PASSWORD = "Correct-Horse-9"
TABLES = {m.class_.__name__: m for m in Base.registry.mappers}


class Stamp(Request):
    at: Timestamp


def rejects(model: type[BaseModel], data: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        model.model_validate(data)


@pytest.mark.parametrize("version", [4, 5, 7])
def test_ids_of_any_uuid_version_are_accepted(version: int) -> None:
    dish = f"01890a5d-ac96-{version}74b-bcce-b302099a8057"
    assert CartItemAddRequest.model_validate({"dish_id": dish, "quantity": 1}).dish_id == UUID(dish)


@pytest.mark.parametrize(
    "change",
    [{"dish_id": "R001"}, {"extra": 1}, *({"quantity": q} for q in (0, 51, True, "3", None))],
)
def test_bad_cart_item_is_rejected(change: dict[str, Any]) -> None:
    rejects(CartItemAddRequest, {"dish_id": ID, "quantity": 1} | change)


@pytest.mark.parametrize(
    "at",
    [
        "2026-12-25T13:30:00",
        "2026-12-25T13:30:00+05:30",
        "2026-12-25",
        "1735142400",
        1735142400,
    ],
)
def test_timestamp_must_be_iso_utc(at: object) -> None:
    rejects(Stamp, {"at": at})


def test_timestamp_is_written_with_z() -> None:
    stamp = Stamp.model_validate({"at": "2026-12-25T13:30:00+00:00"})
    assert stamp.model_dump_json() == '{"at":"2026-12-25T13:30:00Z"}'


def test_email_is_lowercased_and_password_hidden() -> None:
    signup = SignupRequest.model_validate({"email": "Priya@Gmail.COM", "password": PASSWORD})
    assert signup.email == "priya@gmail.com"
    assert PASSWORD not in repr(signup)


@pytest.mark.parametrize(
    "password", ["Short-1", "alllowercaseletters", "lowercase12345", "aB1-" * 33]
)
def test_weak_password_is_rejected_without_showing_it(password: str) -> None:
    with pytest.raises(ValidationError) as caught:
        SignupRequest.model_validate({"email": "a@gmail.com", "password": password})
    assert password not in str(caught.value)


@pytest.mark.parametrize(
    ("password", "accepted"),
    [
        # Three kinds are enough, whichever one is missing. All have exactly 12 characters.
        ("Mangolassi42", True),
        ("mango-lassi4", True),
        ("MANGO-LASSI4", True),
        ("Mango-lassi-", True),
        # Two are not.
        ("mangolassi42", False),
        ("MANGOLASSI42", False),
        ("mango-lassi-", False),
        ("MANGO-LASSI-", False),
        ("MangoLassiXy", False),
        ("1234-5678-90", False),
        # All four kinds do not make up for a missing character.
        ("Mango-lass4", False),
        ("Aa1-" * 32, True),
        ("Aa1-" * 32 + "A", False),
    ],
)
def test_password_length_and_character_kinds(password: str, accepted: bool) -> None:
    body = {"email": "a@gmail.com", "password": password}
    if accepted:
        SignupRequest.model_validate(body)
    else:
        rejects(SignupRequest, body)


def test_login_does_not_judge_password_strength() -> None:
    LoginRequest.model_validate({"email": "a@gmail.com", "password": "x"})


def test_profile_is_null_until_onboarding_and_always_present() -> None:
    user = {"id": ID, "email": "a@b.com", "created_at": "2026-12-25T13:30:00Z"}
    me = MeResponse.model_validate(user | {"profile": None})
    assert me.model_dump(mode="json") == user | {"profile": None}
    rejects(MeResponse, user)


def test_patch_keeps_only_what_was_sent() -> None:
    patch = ProfilePatchRequest.model_validate({"voice_enabled": False, "allergens": []})
    assert patch.model_dump(exclude_unset=True) == {"voice_enabled": False, "allergens": []}


def test_patch_rejects_null() -> None:
    rejects(ProfilePatchRequest, {"allergens": None})
    rejects(GroupItemPatchRequest, {"quantity": None})


def test_unknown_allergen_is_rejected() -> None:
    rejects(ProfilePatchRequest, {"allergens": ["peanuts"]})
    # Replaced by crustaceans and molluscs, which are separate allergies.
    rejects(ProfilePatchRequest, {"allergens": ["shellfish"]})
    assert len(Allergen) == 14


def test_join_must_state_allergens() -> None:
    join = {"share_token": "t", "name": "Priya", "diet": "veg"}
    rejects(GroupJoinRequest, join)
    assert GroupJoinRequest.model_validate(join | {"allergens": []}).allergens == []


@pytest.mark.parametrize("size", [1, 11])
def test_group_size_limits(size: int) -> None:
    rejects(GroupCreateRequest, {"restaurant_id": ID, "max_participants": size})


@pytest.mark.parametrize("value", ["yes", "true", 1])
def test_budget_confirmation_must_be_a_real_boolean(value: object) -> None:
    rejects(OrderPlaceRequest, {"confirmation_id": ID, "budget_confirmed": value})


def test_query_values_arrive_as_text() -> None:
    menu = MenuQuery.model_validate({"allergens_exclude": "peanut,soy", "limit": "50"})
    assert menu.allergens_exclude == [Allergen.PEANUT, Allergen.SOY]
    assert menu.limit == 50
    query = RestaurantQuery.model_validate({"city": "pune", "cuisine": ["thai,north_indian"]})
    assert query.cuisine == ["thai", "north_indian"]
    assert query.is_open is True


def test_search_text_is_trimmed_and_storable() -> None:
    assert RestaurantQuery.model_validate({"city": "pune", "search": " dosa "}).search == "dosa"
    for search in ("a\0b", "x" * 129):
        rejects(RestaurantQuery, {"city": "pune", "search": search})


@pytest.mark.parametrize("limit", [0, 101])
def test_page_limit_bounds(limit: int) -> None:
    rejects(PageQuery, {"limit": limit})


@pytest.mark.parametrize("name", TABLES)
def test_entity_matches_its_table(name: str) -> None:
    fields = getattr(entities, name).model_fields
    columns = {c.key: c.columns[0] for c in TABLES[name].column_attrs if c.key != "tsv"}
    assert fields.keys() == columns.keys()
    nullable = {k for k, f in fields.items() if types.NoneType in get_args(f.annotation)}
    assert nullable == {k for k, c in columns.items() if c.nullable}


def test_enums_match_the_database_rules() -> None:
    allowed = {
        frozenset(re.findall(r"'([^']+)'", found.group(1)))
        for table in Base.metadata.tables.values()
        for rule in table.constraints
        if isinstance(rule, CheckConstraint)
        and (found := re.match(r"^\w+ IN \(([^)]*)\)$", str(rule.sqltext)))
    }
    local = [
        e
        for e in vars(enums).values()
        if isinstance(e, EnumType) and e.__module__ == enums.__name__
    ]
    assert {frozenset(e) for e in [Diet, *local]} == allowed


def test_stored_secrets_are_not_exported() -> None:
    schemas = openapi()["components"]["schemas"]
    fields = {f for s in schemas.values() for f in s.get("properties", {})}
    assert "dish_id" in fields
    assert not {f for f in fields if f.endswith(("_hash", "_enc"))}


def test_entity_reads_an_orm_row() -> None:
    now = datetime.fromisoformat("2026-12-25T13:30:00+00:00")
    row = TABLES["User"].class_(
        id=UUID(ID), email="a@b.com", password_hash="hash", created_at=now, updated_at=now
    )
    assert inspect(row).transient
    user = entities.User.model_validate(row)
    assert user.id == UUID(ID)
    assert "hash=" not in repr(user)


@pytest.mark.parametrize("model", [SignupRequest, LoginRequest])
def test_password_with_broken_unicode_is_rejected(
    model: type[SignupRequest] | type[LoginRequest],
) -> None:
    body = json.loads('{"email": "a@x.in", "password": "Mango-lassi-4\\ud800"}')
    with pytest.raises(ValidationError) as caught:
        model.model_validate(body)
    assert [error["type"] for error in caught.value.errors()] == ["string_unicode"]


@pytest.mark.parametrize("kind", [Name, FreeText])
def test_text_that_postgres_cannot_store_is_rejected(kind: Any) -> None:
    adapter: TypeAdapter[str] = TypeAdapter(kind)
    assert adapter.validate_python(" laptop ") == "laptop"
    with pytest.raises(ValidationError):
        adapter.validate_python("lap\0top")
