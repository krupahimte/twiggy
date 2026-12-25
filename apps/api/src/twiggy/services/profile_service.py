"""The signed-in user's own account and profile."""

from uuid import UUID

from twiggy.domain.errors import ProfileIncompleteError, SessionExpiredError
from twiggy.repositories.profile_repo import ProfileRepo
from twiggy.repositories.user_repo import UserRepo
from twiggy_schemas.entities import Profile, User
from twiggy_schemas.user import MeResponse, ProfilePatchRequest, ProfileResponse

# The table would fill in "nonveg" and no allergens, and an allergic user would look safe to serve.
REQUIRED_AT_FIRST = ("city", "diet", "allergens")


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
        user = await self._user(user_id)
        profile = await self.profiles.get(user_id)
        return MeResponse(
            id=user.id,
            email=user.email,
            profile=_response(profile) if profile else None,
            created_at=user.created_at,
        )

    async def update(self, user_id: UUID, patch: ProfilePatchRequest) -> ProfileResponse:
        """Change the fields that were sent. The first save must say what the user can eat."""
        await self._user(user_id)
        changes = patch.model_dump(mode="json", exclude_unset=True)
        missing = [name for name in REQUIRED_AT_FIRST if name not in changes]
        if not missing:
            return _response(await self.profiles.save(user_id, changes))
        profile = await self.profiles.update(user_id, changes)
        if profile is None:
            raise ProfileIncompleteError(missing)
        return _response(profile)

    async def _user(self, user_id: UUID) -> User:
        user = await self.users.by_id(user_id)
        if user is None:
            # The account was deleted while its session was still alive.
            raise SessionExpiredError
        return user
