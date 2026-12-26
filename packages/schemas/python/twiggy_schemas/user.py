"""Accounts, profiles and access tokens."""

from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, ConfigDict, EmailStr, Field, SecretStr
from pydantic.json_schema import SkipJsonSchema
from pydantic_core import PydanticCustomError

from twiggy_schemas.common import (
    Allergen,
    Diet,
    Flag,
    FreeText,
    Model,
    Name,
    Paise,
    PatchRequest,
    Request,
    Timestamp,
)
from twiggy_schemas.enums import VoiceChoice


def _encodable(value: SecretStr) -> SecretStr:
    # JSON can carry half of a character pair. Secret strings accept it, but hashing cannot.
    try:
        value.get_secret_value().encode()
    except UnicodeEncodeError:
        raise PydanticCustomError("string_unicode", "must be valid Unicode text") from None
    return value


def _strong(value: SecretStr) -> SecretStr:
    raw = value.get_secret_value()
    kinds = (
        any(c.islower() for c in raw),
        any(c.isupper() for c in raw),
        any(c.isdigit() for c in raw),
        any(not c.isalnum() for c in raw),
    )
    if sum(kinds) < 3:
        raise ValueError("use at least 3 of: lowercase, uppercase, digit, symbol")
    return value


Email = Annotated[EmailStr, Field(max_length=320), AfterValidator(str.lower)]
# The upper bound stops a huge password from tying up the hash function.
NewPassword = Annotated[
    SecretStr,
    Field(min_length=12, max_length=128),
    AfterValidator(_encodable),
    AfterValidator(_strong),
]


class SignupRequest(Request):
    model_config = ConfigDict(hide_input_in_errors=True)

    email: Email
    password: NewPassword


class LoginRequest(Request):
    """Skips the strength rules, so a weak guess fails like any other wrong password."""

    model_config = ConfigDict(hide_input_in_errors=True)

    email: Email
    password: Annotated[SecretStr, Field(min_length=1, max_length=128), AfterValidator(_encodable)]


class UserSummary(Model):
    """Returned by signup and login.

    Inferred: every field (id, email, created_at).
    """

    id: UUID
    email: str
    created_at: Timestamp


class ProfileResponse(Model):
    diet: Diet
    allergens: list[Allergen]
    city: str
    default_budget_paise: Paise
    voice_enabled: bool
    voice_choice: VoiceChoice
    has_address: bool


class MeResponse(Model):
    """The signed-in user.

    Inferred: `profile` can be null, because signup does not create one.
    """

    id: UUID
    email: str
    profile: ProfileResponse | None
    created_at: Timestamp


class ProfilePatchRequest(PatchRequest):
    diet: Diet | SkipJsonSchema[None] = None
    allergens: list[Allergen] | SkipJsonSchema[None] = None
    city: Name | SkipJsonSchema[None] = None
    default_budget_paise: Paise | SkipJsonSchema[None] = None
    voice_enabled: Flag | SkipJsonSchema[None] = None
    voice_choice: VoiceChoice | SkipJsonSchema[None] = None
    address: Annotated[FreeText, Field(min_length=1)] | SkipJsonSchema[None] = Field(
        default=None, repr=False
    )


class MemoriesPurgedResponse(Model):
    """How many past orders the assistant has just forgotten."""

    forgotten: int


class TokenCreateRequest(Request):
    label: Name


class TokenSummary(Model):
    id: UUID
    label: str
    last_used_at: Timestamp | None
    created_at: Timestamp


class TokenListResponse(Model):
    items: list[TokenSummary]


class TokenCreatedResponse(Model):
    """The only response that carries the raw token."""

    id: UUID
    label: str
    token: str = Field(repr=False)


class EvalTokenRequest(Request):
    diet: Diet
    allergens: list[Allergen]
    city: Name
    budget_paise: Paise


class EvalTokenResponse(Model):
    token: str = Field(repr=False)
    user_id: UUID
