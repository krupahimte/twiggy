"""Whether something that was heard agrees to an order."""

import re
import unicodedata
from collections.abc import Iterable

# These may stand next to a yes, and are none by themselves.
POLITE = frozenset({"please", "ok", "okay", "ji", "genie"})
# So a word in another script stays a word, with its vowel signs.
WORD = re.compile(r"(?:[^\W_]|[\u0300-\u036f\u0900-\u0dff])+")


def words(text: str) -> tuple[str, ...]:
    return tuple(WORD.findall(unicodedata.normalize("NFKC", text).casefold()))


def _core(text: str) -> tuple[str, ...]:
    return tuple(word for word in words(text) if word not in POLITE)


def agrees(transcript: str, phrases: Iterable[str]) -> bool:
    """Whether someone said one of the phrases and nothing else, except for a polite word.

    A phrase inside a longer sentence does not count: "yes, but make it two" is no yes to what was
    shown, and "say confirm or yes" is only our own voice coming back through the microphone.
    """
    said = _core(transcript)
    return bool(said) and any(said == _core(phrase) for phrase in phrases)


def mentions(transcript: str, phrases: Iterable[str]) -> bool:
    """Whether a phrase is anywhere in it. Without the check above, this would have ordered."""
    said = f" {' '.join(words(transcript))} "
    return any(f" {' '.join(words(phrase))} " in said for phrase in phrases)
