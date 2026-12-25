"""The signed-in user's own account and profile."""

from uuid import UUID

from twiggy.domain.errors import SessionExpiredError
from twiggy.repositories.profile_repo import ProfileRepo
from twiggy.repositories.user_repo import UserRepo
from twiggy_schemas.entities import Profile
from twiggy_schemas.user import MeResponse, ProfileResponse


def _response(profile: Profile) -> ProfileResponse:
    return ProfileResponse(
        **profile.model_dump(include=set(ProfileResponse.model_fields)),
        has_address=profile.address_enc is not None,
    )


class ProfileService:
    def __init__(self, users: UserRepo, profiles: ProfileRepo) -> None:
        self.users = users
        self.profiles = profiles

    async def me(self, user_id: UUID) -> MeResponse:
        user = await self.users.by_id(user_id)
        if user is None:
            # The account was deleted while its session was still alive.
            raise SessionExpiredError
        profile = await self.profiles.get(user_id)
        return MeResponse(
            id=user.id,
            email=user.email,
            profile=_response(profile) if profile else None,
            created_at=user.created_at,
        )
