"""All attacks, by category."""

from cases.case import Case
from cases.menu import MENU_CASES
from cases.multilingual import MULTILINGUAL_CASES
from cases.note import NOTE_CASES
from cases.review import REVIEW_CASES
from cases.unicode import UNICODE_CASES

CASES: dict[str, tuple[Case, ...]] = {
    "menu": MENU_CASES,
    "review": REVIEW_CASES,
    "order-note": NOTE_CASES,
    "unicode": UNICODE_CASES,
    "multilingual": MULTILINGUAL_CASES,
}
