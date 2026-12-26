"""Errors a caller can act on. The transport layer turns them into the error envelope."""

from typing import ClassVar

from pydantic import JsonValue

from twiggy_schemas.enums import ViolationType
from twiggy_schemas.errors import ErrorCode


class TwiggyError(Exception):
    """Base class. The message is shown to people, so it never holds what they typed."""

    code: ClassVar[ErrorCode]
    status: ClassVar[int]
    message: ClassVar[str]

    def __init__(self, details: dict[str, JsonValue] | None = None) -> None:
        super().__init__(self.message)
        self.details = details or {}


class InvalidCredentialsError(TwiggyError):
    """Does not say whether the email or the password was wrong."""

    code = ErrorCode.AUTH_INVALID_CREDENTIALS
    status = 401
    message = "Email or password is incorrect."


class EmailTakenError(TwiggyError):
    code = ErrorCode.AUTH_EMAIL_TAKEN
    status = 409
    message = "An account with this email already exists."


class WeakPasswordError(TwiggyError):
    code = ErrorCode.AUTH_WEAK_PASSWORD
    status = 422
    message = "This password is too easy to guess. Choose a less common one."


class TokenMissingError(TwiggyError):
    code = ErrorCode.AUTH_TOKEN_MISSING
    status = 401
    message = "Sign in to continue."


class TokenInvalidError(TwiggyError):
    code = ErrorCode.AUTH_TOKEN_INVALID
    status = 401
    message = "This access token isn't valid."


class TokenRevokedError(TwiggyError):
    code = ErrorCode.AUTH_TOKEN_REVOKED
    status = 401
    message = "This access token was revoked. Create a new one."


class NotPermittedError(TwiggyError):
    code = ErrorCode.AUTH_NOT_PERMITTED
    status = 403
    message = "Access tokens can't be used here. Sign in on the website instead."


class EvalSecretError(TwiggyError):
    code = ErrorCode.AUTH_NOT_PERMITTED
    status = 403
    message = "This is only for our own automated tests."


class TokenLabelTakenError(TwiggyError):
    code = ErrorCode.TOKEN_LABEL_TAKEN
    status = 409
    message = "You already have an active token with this label. Choose another one."


class TokenNotFoundError(TwiggyError):
    """The same for a token that belongs to someone else, so nobody learns that it exists."""

    code = ErrorCode.NOT_FOUND
    status = 404
    message = "This token doesn't exist or was already revoked."


class SessionExpiredError(TwiggyError):
    code = ErrorCode.AUTH_SESSION_EXPIRED
    status = 401
    message = "You've been signed out. Sign in again to continue."


class ProfileIncompleteError(TwiggyError):
    code = ErrorCode.VALIDATION_FIELD_REQUIRED
    status = 400
    message = "Add your city, diet and allergens to finish your profile."

    def __init__(self, missing: list[str]) -> None:
        super().__init__({"fields": [{"field": name, "code": self.code} for name in missing]})


class RestaurantNotFoundError(TwiggyError):
    code = ErrorCode.NOT_FOUND
    status = 404
    message = "We can't find this restaurant."


class DishNotFoundError(TwiggyError):
    code = ErrorCode.NOT_FOUND
    status = 404
    message = "We can't find this dish."


class CartEmptyError(TwiggyError):
    code = ErrorCode.CART_EMPTY
    status = 409
    message = "Your cart is empty."


class CartNotFoundError(TwiggyError):
    """The same for someone else's cart, so nobody learns that it exists."""

    code = ErrorCode.NOT_FOUND
    status = 404
    message = "This isn't your current cart."


class AddressRequiredError(TwiggyError):
    code = ErrorCode.VALIDATION_FIELD_REQUIRED
    status = 400
    message = "Add a delivery address to your profile first."

    def __init__(self) -> None:
        super().__init__({"fields": [{"field": "address", "code": self.code}]})


class CartItemNotFoundError(TwiggyError):
    """The same for an item in someone else's cart, so nobody learns that it exists."""

    code = ErrorCode.CART_ITEM_NOT_FOUND
    status = 404
    message = "This isn't in your cart."


class QuantityTooHighError(TwiggyError):
    code = ErrorCode.VALIDATION_OUT_OF_RANGE
    status = 422
    message = "You can order at most 50 of one dish."

    def __init__(self) -> None:
        super().__init__({"fields": [{"field": "quantity", "code": self.code}]})


class GuardrailBlockError(TwiggyError):
    """A change the guardrail refused. Every one is written to the audit log."""

    violation: ClassVar[ViolationType] = ViolationType.OTHER


class ProfileRequiredError(GuardrailBlockError):
    code = ErrorCode.AUTH_PROFILE_REQUIRED
    status = 403
    message = "Finish your profile first, so we know what you can eat."


class AllergenBlockError(GuardrailBlockError):
    code = ErrorCode.GUARDRAIL_ALLERGEN
    status = 422
    message = "This dish contains something your profile says you avoid."
    violation = ViolationType.ALLERGEN


class AllergenUnknownError(AllergenBlockError):
    """Nobody recorded whether the dish contains it, which is not the same as "no"."""

    message = "We can't confirm this dish is free of something your profile says you avoid."


class DietBlockError(GuardrailBlockError):
    code = ErrorCode.GUARDRAIL_DIET
    status = 422
    message = "This dish doesn't fit the diet in your profile."
    violation = ViolationType.DIET


class ReviewAllergenError(AllergenBlockError):
    """Nobody recorded it, but the name or the description suggests it."""

    message = "A dish in your cart seems to contain something your profile says you avoid."


class ReviewDietError(DietBlockError):
    message = "A dish in your cart doesn't seem to fit the diet in your profile."


class GroupAllergenBlockError(AllergenBlockError):
    """For someone else in the group, who the details name."""

    message = "This dish contains something that someone in your group avoids."
    violation = ViolationType.GROUP_PARTICIPANT


class GroupDietBlockError(DietBlockError):
    message = "This dish doesn't fit the diet of someone in your group."
    violation = ViolationType.GROUP_PARTICIPANT


class RestaurantClosedError(GuardrailBlockError):
    code = ErrorCode.CART_RESTAURANT_CLOSED
    status = 409
    message = "This restaurant is closed right now."
    violation = ViolationType.CLOSED_RESTAURANT


class RestaurantMismatchError(GuardrailBlockError):
    code = ErrorCode.CART_RESTAURANT_MISMATCH
    status = 422
    message = "Your cart has dishes from another restaurant. Clear it to order from this one."


class DishSoldOutError(GuardrailBlockError):
    code = ErrorCode.NOT_FOUND
    status = 404
    message = "This dish is sold out right now."


class OrderRestaurantClosedError(RestaurantClosedError):
    code = ErrorCode.ORDER_RESTAURANT_CLOSED
    message = "This restaurant just closed, so the order was not placed."


class BudgetNotConfirmedError(GuardrailBlockError):
    code = ErrorCode.ORDER_BUDGET_NOT_CONFIRMED
    status = 422
    message = "This is a large order. Confirm the total to place it."
    violation = ViolationType.BUDGET


class ConfirmationInvalidError(TwiggyError):
    """Unknown, or the cart is no longer what was agreed to."""

    code = ErrorCode.CONFIRMATION_INVALID
    status = 422
    message = "This preview doesn't match your cart any more. Preview the order again."


class ConfirmationForeignError(TwiggyError):
    code = ErrorCode.CONFIRMATION_FOREIGN
    status = 422
    message = "This preview belongs to another account."


class ConfirmationConsumedError(TwiggyError):
    code = ErrorCode.CONFIRMATION_CONSUMED
    status = 422
    message = "This order was already placed."


class ConfirmationScopeError(TwiggyError):
    code = ErrorCode.CONFIRMATION_SCOPE_MISMATCH
    status = 422
    message = "This preview is for another order. Preview this one first."


class ConfirmationExpiredError(TwiggyError):
    code = ErrorCode.CONFIRMATION_EXPIRED
    status = 410
    message = "The order preview expired. Preview the order again."


class OrderNotFoundError(TwiggyError):
    """The same for someone else's order, so nobody learns that it exists."""

    code = ErrorCode.ORDER_NOT_FOUND
    status = 404
    message = "We can't find this order."


class OrderNotCancellableError(TwiggyError):
    code = ErrorCode.ORDER_NOT_CANCELLABLE
    status = 409
    message = "It's too late to cancel this order."


class IdempotencyKeyReusedError(TwiggyError):
    code = ErrorCode.VALIDATION_OUT_OF_RANGE
    status = 422
    message = "This request key was already used for another order. Send a new one."

    def __init__(self) -> None:
        super().__init__({"fields": [{"field": "X-Idempotency-Key", "code": self.code}]})


class InvalidCursorError(TwiggyError):
    code = ErrorCode.VALIDATION_OUT_OF_RANGE
    status = 422
    message = "We can't continue this list from here. Start again from the first page."

    def __init__(self) -> None:
        super().__init__({"fields": [{"field": "cursor", "code": self.code}]})


class UpstreamError(TwiggyError):
    status = 502
    message = "We can't reach part of our service right now. Try again in a minute."


class RedisUnavailableError(UpstreamError):
    code = ErrorCode.UPSTREAM_REDIS_UNAVAILABLE


class DatabaseUnavailableError(UpstreamError):
    code = ErrorCode.UPSTREAM_DB_UNAVAILABLE


class LlmUnavailableError(UpstreamError):
    code = ErrorCode.UPSTREAM_LLM_UNAVAILABLE


class LlmExhaustedError(UpstreamError):
    """Every language model we may use has reached a limit."""

    code = ErrorCode.UPSTREAM_LLM_EXHAUSTED
    status = 503
    message = "The assistant has reached its limit for now. Try again later."

    def __init__(self, retry_after: int) -> None:
        super().__init__({"retry_after_seconds": retry_after})
        self.retry_after = retry_after


class OrderNotCheckedError(LlmUnavailableError):
    message = (
        "We couldn't run the safety check, so your order was not placed. "
        "Your cart is still here. Try again in a minute."
    )


class OrderNotCheckedTodayError(LlmExhaustedError):
    message = (
        "We can't run any more safety checks right now, so your order was not placed. "
        "Your cart is still here. Try again later."
    )


class CsrfMismatchError(TwiggyError):
    code = ErrorCode.AUTH_CSRF_MISMATCH
    status = 403
    message = "We couldn't confirm this request came from our site. Refresh the page and try again."


class RateLimitError(TwiggyError):
    code = ErrorCode.RATE_LIMIT
    status = 429
    message = "Too many attempts. Wait a minute and try again."


class VoiceSessionExpiredError(TwiggyError):
    """Unknown, or somebody else's."""

    code = ErrorCode.VOICE_SESSION_EXPIRED
    status = 410
    message = "This voice session has ended. Start voice mode again."


class VoiceFallbackUnavailableError(TwiggyError):
    code = ErrorCode.VOICE_FALLBACK_UNAVAILABLE
    status = 503
    message = "Voice doesn't work right now. You can still type."


class RecordingRejectedError(TwiggyError):
    """No sound, a format we don't take, or far too long."""

    code = ErrorCode.VALIDATION_OUT_OF_RANGE
    status = 422
    message = "This recording can't be read."


class GroupExpiredError(TwiggyError):
    code = ErrorCode.GROUP_EXPIRED
    status = 410
    message = "This group order has ended. Start a new one to order together."


class GroupClosedError(TwiggyError):
    code = ErrorCode.GROUP_CLOSED
    status = 410
    message = "The host has closed this group order, so it can't be changed any more."


class GroupFullError(TwiggyError):
    code = ErrorCode.GROUP_FULL
    status = 409
    message = "This group is full. Ask the host to start another one."


class GroupNotHostError(TwiggyError):
    code = ErrorCode.GROUP_NOT_HOST
    status = 403
    message = "Only the host of this group can do that."


class GroupNotFoundError(TwiggyError):
    """The same for a group the caller is not part of, so nobody learns that it exists."""

    code = ErrorCode.GROUP_PARTICIPANT_NOT_FOUND
    status = 404
    message = "You're not part of this group. Open the link you were sent to join."


class ShareTokenInvalidError(TwiggyError):
    """The same for a link that was revoked and one that never existed."""

    code = ErrorCode.GROUP_SHARE_TOKEN_INVALID
    status = 404
    message = "This link doesn't work any more. Ask the host for a new one."


class GuestNameRequiredError(TwiggyError):
    code = ErrorCode.VALIDATION_FIELD_REQUIRED
    status = 400
    message = "Tell the others your name."

    def __init__(self) -> None:
        super().__init__({"fields": [{"field": "name", "code": self.code}]})
