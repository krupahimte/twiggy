import pytest

from twiggy.services.common_passwords import LIST, is_common, normalize


@pytest.mark.parametrize(
    ("password", "base"),
    [
        ("Password1234!", "password"),
        ("xxxPassword1!", "password"),
        ("Aaaaaaaaaaa1!", ""),
        ("1234567890!@", ""),
        ("p4ssw0rd", "p4ssw0rd"),
        ("oops-a-daisy", "oops-a-daisy"),
    ],
)
def test_normalize(password: str, base: str) -> None:
    assert normalize(password) == base


@pytest.mark.parametrize(
    "password", ["Password1234!", "QWERTY-123456", "Dragon!!!!2024", "Aaaaaaaaaaa1!"]
)
def test_dressed_up_common_password_is_caught(password: str) -> None:
    assert is_common(password)


@pytest.mark.parametrize(
    "password", ["Correct-horse-battery-9", "vT9#kLm2$wQx", "मेरा-पासवर्ड-Mango-7"]
)
def test_uncommon_password_passes(password: str) -> None:
    assert not is_common(password)


def test_every_entry_on_the_list_is_caught() -> None:
    entries = LIST.read_text("ascii").splitlines()
    assert len(entries) == 10_001
    assert all(is_common(entry) for entry in entries)
