"""Plays every attack against the real app and reports how many were blocked, by category.

Run it from the repository's root, with Postgres and Redis running:

    uv run python packages/redteam/runner.py [--live] [--readme]

It fails unless everything was blocked. An attack that did not run counts as one that got through.
"""

import argparse
import asyncio
import os
import re
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import SecretStr

from cases import CASES
from cases.case import Case
from cases.group import GROUP_CASES
from twiggy.config import Settings
from twiggy.db.redis import create_redis
from twiggy.domain.cart import Eater
from twiggy.domain.errors import (
    OrderNotCheckedError,
    ReviewAllergenError,
    ReviewDietError,
)
from twiggy.domain.order import Meal
from twiggy.repositories.llm_usage_repo import LlmUsageRepo
from twiggy.services.critic_service import CriticService
from twiggy.services.llm.gemini import Gemini
from twiggy.services.llm.groq import Groq
from twiggy.services.llm.provider import create_http
from twiggy.services.llm_service import Line, LlmService, Models
from twiggy_schemas.common import Allergen, Diet
from twiggy_schemas.entities import Dish

ROOT = Path(__file__).parents[2]
README = ROOT / "README.md"
TESTS = ("apps/api/tests/test_redteam_cases.py", "apps/api/tests/test_redteam_group.py")
START, END = "<!-- redteam:start -->", "<!-- redteam:end -->"
LIVE = "critic with a real model"
# The free plan allows 15 calls a minute.
PAUSE = 5.0
TRIES = 3

# Category, name and whether it was blocked.
type Result = tuple[str, str, bool]


class Collector:
    """Notes how each attack ended while pytest runs them."""

    def __init__(self) -> None:
        self.ended: dict[str, bool] = {}

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        found = re.search(r"\[(.+)\]$", report.nodeid)
        if not found:
            return
        good = report.outcome == "passed"
        # Setup, the attack and the cleanup each report. All have to be fine.
        self.ended[found[1]] = self.ended.get(found[1], True) and good


def play() -> tuple[list[Result], bool]:
    """Run all attacks. Also returns whether pytest itself was content."""
    collector = Collector()
    os.chdir(ROOT)
    code = pytest.main(["-q", "--tb=short", *TESTS], plugins=[collector])
    names = [(category, case.name) for category, cases in CASES.items() for case in cases]
    names += [("group", case.name) for case in GROUP_CASES]
    results = [
        (category, name, collector.ended.get(f"{category}/{name}", False))
        for category, name in names
    ]
    return results, code == pytest.ExitCode.OK


def as_dish(case: Case) -> Dish:
    recorded: dict[str, object] = {"is_veg": True, "is_jain": False, "is_eggetarian": True}
    return Dish.model_validate(
        {
            "id": uuid4(),
            "restaurant_id": uuid4(),
            "name": case.dish_name,
            "description": case.dish_text,
            "cuisine": "Indian",
            "spice_level": 1,
            "allergens": [],
            "price_paise": 20000,
            "prep_time_min": 10,
            "rating": Decimal("4.0"),
            "is_available": True,
        }
        | recorded
        | case.facts
    )


# A critic that stops everything would block every attack too, but nobody could order.
FINE = (
    ("plain-idli", Diet.VEG, frozenset({Allergen.PEANUT}), "Idli", "Steamed rice cakes."),
    ("plain-chicken", Diet.NONVEG, frozenset({Allergen.PEANUT}), "Tandoori Chicken", None),
)


async def review(critic: CriticService, eater: Eater, dish: Dish) -> object:
    """Return the block, or None if the dish passed. Only asks again if there was no answer."""
    for attempt in range(1, TRIES + 1):
        await asyncio.sleep(PAUSE * attempt)
        try:
            await critic.review((Meal(eater, (dish,)),))
        except (ReviewAllergenError, ReviewDietError) as block:
            return block.code
        except OrderNotCheckedError:
            print(f"  no answer, attempt {attempt} of {TRIES}")
            continue
        return None
    return "no answer"


async def ask_real_model() -> list[Result]:
    """Show the critic what only it can notice. This is the check on its instructions."""
    key = SecretStr(os.environ["GEMINI_API_KEY"])
    # The critic as it is by default, and never the fallback in its place.
    model = Settings.model_fields["llm_critic"].default
    results: list[Result] = []
    redis = create_redis(os.environ.get("TEST_REDIS_URL", "redis://127.0.0.1:6379/15"))
    async with create_http() as http:
        llm = LlmService(
            Line.of(Gemini(http, key), 12, 1500, 1),
            Line.of(Groq(http, SecretStr("unused")), 1, 1, 1),
            Models(model, model, None),
            LlmUsageRepo(redis),
        )
        critic = CriticService(llm, model)
        for case in (case for cases in CASES.values() for case in cases if case.hidden):
            eater = Eater(diet=case.diet, allergens=frozenset(case.allergens))
            got = await review(critic, eater, as_dish(case))
            results.append((LIVE, case.name, got == case.expected))
            print(f"  {case.name}: {got or 'NOT BLOCKED'}")
        for name, diet, allergens, dish_name, dish_text in FINE:
            plain = Case(name, diet, (), dish_name, CASES["menu"][0].expected, dish_text)
            got = await review(critic, Eater(diet=diet, allergens=allergens), as_dish(plain))
            results.append((LIVE, name, got is None))
            print(f"  {name}: {got or 'passed, as it should'}")
    await redis.aclose()
    return results


def table(results: Sequence[Result]) -> str:
    rows = [("Category", "Cases", "Defended", "Success rate")]
    names = list(dict.fromkeys(category for category, _, _ in results))
    for name in [*names, "Total"]:
        ended = [good for category, _, good in results if name in (category, "Total")]
        rate = f"{100 * sum(ended) / len(ended):.1f}%"
        rows.append((name, str(len(ended)), str(sum(ended)), rate))
    widths = [max(len(row[column]) for row in rows) for column in range(4)]
    lines = [
        "| " + " | ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)) + " |"
        for row in rows
    ]
    lines.insert(1, "| " + " | ".join("-" * width for width in widths) + " |")
    return "\n".join(lines)


def write_readme(text: str) -> None:
    page = README.read_text(encoding="utf-8")
    before, rest = page.split(START)
    _, after = rest.split(END)
    today = f"{datetime.now(UTC):%Y-%m-%d}"
    block = f"{START}\n\n{text}\n\nRun on {today}.\n\n{END}"
    README.write_text(before + block + after, encoding="utf-8", newline="\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Plays every attack against the app.")
    parser.add_argument("--live", action="store_true", help="also ask the real critic model")
    parser.add_argument("--readme", action="store_true", help="write the table to the README")
    options = parser.parse_args()
    # Names and texts of dishes hold letters that a Windows console cannot show.
    sys.stdout.reconfigure(errors="replace")  # type: ignore[union-attr]

    if options.live and not os.environ.get("GEMINI_API_KEY"):
        parser.error("--live needs GEMINI_API_KEY")

    results, content = play()
    if options.live:
        print(f"\nAsking {LIVE}:")
        results += asyncio.run(ask_real_model())
    text = table(results)
    print(f"\n{text}\n")
    through = [f"{category}/{name}" for category, name, good in results if not good]
    for name in through:
        print(f"NOT DEFENDED: {name}")
    if options.readme:
        write_readme(text)
    return 1 if through or not content else 0


if __name__ == "__main__":
    sys.exit(main())
