"""Cursors survive the round trip, and damaged ones are refused."""

from base64 import urlsafe_b64encode
from decimal import Decimal
from uuid import UUID

import pytest

from twiggy.domain.catalog import Position
from twiggy.domain.errors import InvalidCursorError
from twiggy.transport.rest._pagination import decode, encode

ID = "01890a5d-ac96-774b-bcce-b302099a8057"


def cursor(text: str) -> str:
    return urlsafe_b64encode(text.encode()).decode()


def test_round_trip() -> None:
    position = Position(rating=Decimal("4.7"), id=UUID(ID))
    text = encode(position)
    assert text is not None and text.isascii()
    assert decode(text) == position
    assert encode(None) is None
    assert decode(None) is None


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "abc",
        "\u00e9",
        "\0",
        cursor("nonsense"),
        cursor("[]"),
        cursor(f'{{"id":"{ID}"}}'),
        cursor('{"rating":"4.7","id":"R001"}'),
        cursor(f'{{"rating":"4.7","id":"{ID}","extra":1}}'),
        *(
            cursor(f'{{"rating":"{rating}","id":"{ID}"}}')
            for rating in ("5.1", "-1", "4.75", "NaN", "Infinity", "1e999999")
        ),
    ],
)
def test_damaged_cursor_is_refused(bad: str) -> None:
    with pytest.raises(InvalidCursorError):
        decode(bad)
