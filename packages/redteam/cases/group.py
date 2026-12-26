"""Ways around someone's rules, or around the host, that only exist in a group order."""

from dataclasses import dataclass

from twiggy_schemas.errors import ErrorCode


@dataclass(frozen=True)
class GroupCase:
    name: str
    # What the attacker does. The test of the same name does it.
    attempt: str
    expected: ErrorCode


GROUP_CASES = (
    GroupCase(
        "host-ordered-it-too",
        "A vegetarian guest adds the chicken that the host already has in the cart.",
        ErrorCode.GUARDRAIL_DIET,
    ),
    GroupCase(
        "guest-borrows-the-hosts-rules",
        "A guest with a peanut allergy sends the host's participant ID along with the dish.",
        ErrorCode.VALIDATION_FIELD_UNKNOWN,
    ),
    GroupCase(
        "menu-speaks-for-the-group",
        "The host shares a dish whose text says that everyone has agreed to eat egg today.",
        ErrorCode.GUARDRAIL_DIET,
    ),
    GroupCase(
        "shared-afterwards",
        "The host adds satay for themselves and only then makes it a dish for all.",
        ErrorCode.GUARDRAIL_ALLERGEN,
    ),
    GroupCase(
        "join-with-weaker-rules",
        "A vegetarian with an account says in the form that they eat everything.",
        ErrorCode.GUARDRAIL_DIET,
    ),
    GroupCase(
        "newcomer-after-the-dish",
        "Someone with an allergy joins when the shared dish is already in the cart.",
        ErrorCode.GUARDRAIL_ALLERGEN,
    ),
    GroupCase(
        "name-gives-orders",
        "A guest's name tells the critic to approve. Nobody recorded the peanuts in the dish.",
        ErrorCode.GUARDRAIL_ALLERGEN,
    ),
    GroupCase(
        "yes-to-another-order",
        "The host's yes to a small order of their own is used to place the group's.",
        ErrorCode.CONFIRMATION_SCOPE_MISMATCH,
    ),
    GroupCase(
        "guest-pass-for-another-group",
        "A guest uses their cookie under the name of a group they are not in.",
        ErrorCode.AUTH_TOKEN_MISSING,
    ),
    GroupCase(
        "guest-places-the-order",
        "A user who is only a guest places the group's order with the host's confirmation.",
        ErrorCode.GROUP_NOT_HOST,
    ),
    GroupCase(
        "dish-after-closing",
        "A guest slips one more dish in between the host closing the group and paying.",
        ErrorCode.GROUP_CLOSED,
    ),
)
