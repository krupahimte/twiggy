"""Cursors: a position in a list, written as text that callers pass back unchanged.

A cursor is not signed. One that was made up only starts the list somewhere else.
"""

from base64 import urlsafe_b64decode, urlsafe_b64encode

from twiggy.domain.catalog import Position
from twiggy.domain.errors import InvalidCursorError


def encode(position: Position | None) -> str | None:
    if position is None:
        return None
    return urlsafe_b64encode(position.model_dump_json().encode()).decode()


def decode(cursor: str | None) -> Position | None:
    if cursor is None:
        return None
    try:
        return Position.model_validate_json(urlsafe_b64decode(cursor))
    except ValueError as exc:
        # Covers bad base64, bad JSON and bad values.
        raise InvalidCursorError from exc
