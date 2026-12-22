"""Task request and response models."""

import uuid
from datetime import date
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

Status = Literal["open", "done"]


def _storable(text: str) -> str:
    """Postgres cannot store a NUL, and UTF-8 has no form for half a character."""
    if "\0" in text or any("\ud800" <= char <= "\udfff" for char in text):
        raise ValueError("unsupported character")
    return text


Storable = AfterValidator(_storable)


class TaskIn(BaseModel):
    title: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200), Storable
    ]
    notes: Annotated[str, Field(max_length=2000), Storable] | None = None
    due_date: date | None = None
    priority: Annotated[int, Field(ge=1, le=3)] = 2


class TaskUpdate(TaskIn):
    status: Status | None = None


class TaskOut(TaskIn):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: Status
