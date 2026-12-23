"""One line in the owner's words."""

import unicodedata
import uuid
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints

MAX_TEXT = 200
# Controls, invisible characters, line breaks and half characters.
_HIDDEN = frozenset({"Cc", "Cf", "Cs", "Zl", "Zp"})
_JOINERS = "\u200c\u200d"  # invisible too, but Persian and many emoji are written with them


def one_plain_line(text: str) -> str:
    if any(unicodedata.category(char) in _HIDDEN and char not in _JOINERS for char in text):
        raise ValueError("use one line of plain text")
    return text


PreferenceText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TEXT),
    AfterValidator(one_plain_line),
]


class PreferenceIn(BaseModel):
    text: PreferenceText


class PreferenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    text: str
