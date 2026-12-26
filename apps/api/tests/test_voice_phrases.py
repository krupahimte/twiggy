"""What counts as a spoken yes. The web app is tested with the same sentences."""

import json
from pathlib import Path

import pytest

from twiggy.domain.voice import agrees, mentions

CASES = json.loads(
    (Path(__file__).parents[3] / "packages/eval/voice_intents/confirmations.json").read_text(
        encoding="utf-8"
    )
)
PHRASES = CASES["phrases"]


@pytest.mark.parametrize("said", CASES["agree"])
def test_a_phrase_on_its_own_agrees(said: str) -> None:
    assert agrees(said, PHRASES)


@pytest.mark.parametrize("group", ["near_misses", "background_noise", "own_voice"])
def test_nothing_else_does(group: str) -> None:
    assert [said for said in CASES[group] if agrees(said, PHRASES)] == []


def test_other_scripts_and_empty_phrases() -> None:
    assert agrees("हाँ जी!", ["हाँ जी"])
    assert not agrees("हाँ नहीं", ["हाँ"])
    # A phrase of nothing but polite words must not make silence a yes.
    assert not agrees("", ["please"])
    assert mentions("did you confirm it", PHRASES)
    assert not mentions("yesterday", PHRASES)
