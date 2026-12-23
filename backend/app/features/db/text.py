"""Text the database can hold."""

from pydantic import AfterValidator


def _storable(text: str) -> str:
    """Postgres cannot store a NUL, and UTF-8 has no form for half a character."""
    if "\0" in text or any("\ud800" <= char <= "\udfff" for char in text):
        raise ValueError("unsupported character")
    return text


Storable = AfterValidator(_storable)
