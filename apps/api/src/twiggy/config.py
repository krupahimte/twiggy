"""Settings read from the environment."""

import os


def database_url() -> str:
    """Return DATABASE_URL, or fail with a message that says what is missing."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    return url
