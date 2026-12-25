"""Building blocks shared by every API shape."""

from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Annotated, Any, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

INT4_MAX = 2**31 - 1


class Diet(StrEnum):
    VEG = "veg"
    NONVEG = "nonveg"
    JAIN = "jain"
    EGGETARIAN = "eggetarian"


class Allergen(StrEnum):
    """The 14 allergens that EU law requires food businesses to declare."""

    CELERY = "celery"
    CRUSTACEANS = "crustaceans"
    DAIRY = "dairy"
    EGG = "egg"
    FISH = "fish"
    GLUTEN = "gluten"
    LUPIN = "lupin"
    MOLLUSCS = "molluscs"
    MUSTARD = "mustard"
    PEANUT = "peanut"
    SESAME = "sesame"
    SOY = "soy"
    SULPHITES = "sulphites"
    TREE_NUT = "tree_nut"


def _require_iso(value: object) -> object:
    # Pydantic also reads numbers and numeric strings as Unix timestamps.
    if isinstance(value, datetime) or (isinstance(value, str) and "T" in value.upper()):
        return value
    raise ValueError("must be an ISO-8601 timestamp")


def _require_utc(value: datetime) -> datetime:
    if value.utcoffset() != timedelta(0):
        raise ValueError("must be in UTC")
    return value.astimezone(UTC)


Timestamp = Annotated[AwareDatetime, BeforeValidator(_require_iso), AfterValidator(_require_utc)]


def _storable(value: str) -> str:
    # Valid in JSON, but Postgres cannot store it in text.
    if "\0" in value:
        raise ValueError("must not contain a null character")
    return value


# Strict, because Pydantic otherwise reads `true` as 1 and "3" as 3.
Paise = Annotated[int, Field(strict=True, ge=0, le=INT4_MAX)]
Flag = Annotated[bool, Field(strict=True)]
Quantity = Annotated[int, Field(strict=True, ge=1, le=50)]
Name = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=120),
    AfterValidator(_storable),
]
FreeText = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=2000), AfterValidator(_storable)
]
Rating = Annotated[float, Field(ge=0, le=5)]
SpiceLevel = Annotated[int, Field(ge=0, le=5)]


class Model(BaseModel):
    """Base for entities and responses. Can be built from an ORM row."""

    model_config = ConfigDict(from_attributes=True)


class Request(BaseModel):
    """Base for request bodies and queries. Unknown fields are an error."""

    model_config = ConfigDict(extra="forbid")


def _drop_defaults(schema: dict[str, Any]) -> None:
    for prop in schema.get("properties", {}).values():
        prop.pop("default", None)


class PatchRequest(Request):
    """Base for partial updates. A field may be left out, but not sent as null.

    Read the changes with `model_dump(exclude_unset=True)`.
    """

    model_config = ConfigDict(json_schema_extra=_drop_defaults)

    @model_validator(mode="after")
    def _reject_null(self) -> Self:
        nulls = sorted(f for f in self.model_fields_set if getattr(self, f) is None)
        if nulls:
            raise ValueError(f"cannot be null: {', '.join(nulls)}")
        return self


class Query(Request):
    """Base for query strings, where every value arrives as text."""


class PageQuery(Query):
    cursor: str | None = Field(default=None, max_length=512)
    limit: int = Field(default=20, ge=1, le=100)


def _split(value: object) -> object:
    parts = [value] if isinstance(value, str) else value
    if not isinstance(parts, list):
        return parts
    return [s for p in parts for s in (p.split(",") if isinstance(p, str) else [p]) if s != ""]


# Accepts `a,b` and also ["a,b"], which is how a web framework passes a repeated parameter.
type CommaList[T] = Annotated[list[T], BeforeValidator(_split)]


class Page[T](Model):
    items: list[T]
    next_cursor: str | None
    page_size: int
