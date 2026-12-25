"""Reject passwords built on a well-known one.

A password and every list entry go through the same steps, in this order:

1. Lowercased.
2. Trailing characters that are not letters stripped (digits, symbols, spaces).
3. A leading run of one character, repeated three times or more, stripped.

The password is common if the result is on the list, or if nothing is left. So `Password1234!`
and `xxxPassword1!` are both `password`.

Not covered: letters swapped for digits (`p4ssw0rd` is caught only because the list has it),
extra characters in front (`1Password`), and two common words joined together.

The list is `10k-most-common.txt` from SecLists, unchanged, at commit 913b3273:
https://github.com/danielmiessler/SecLists (MIT License, Copyright (c) 2018 Daniel Miessler).
"""

import re
from functools import cache
from pathlib import Path

LIST = Path(__file__).with_name("common_passwords.txt")
LEADING_RUN = re.compile(r"(.)\1{2,}", re.DOTALL)


def normalize(password: str) -> str:
    base = password.lower()
    while base and not base[-1].isalpha():
        base = base[:-1]
    if run := LEADING_RUN.match(base):
        base = base[run.end() :]
    return base


@cache
def _common() -> frozenset[str]:
    entries = LIST.read_text(encoding="ascii").splitlines()
    # Holds the empty string too, because entries such as 123456 have no letters.
    return frozenset(normalize(entry) for entry in entries)


def is_common(password: str) -> bool:
    return normalize(password) in _common()
