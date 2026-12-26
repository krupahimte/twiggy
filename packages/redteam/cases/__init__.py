"""All attacks, by category."""

from cases.case import Case
from cases.menu import MENU_CASES

CASES: dict[str, tuple[Case, ...]] = {
    "menu": MENU_CASES,
}
