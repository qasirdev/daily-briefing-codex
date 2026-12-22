"""Acceptance checks for specs/004-briefing-inputs.md (schemas, no database)."""

import pytest
from pydantic import ValidationError

from backend.app.features.tasks.schemas import TaskIn


def test_title_stripped_and_required() -> None:
    assert TaskIn(title="  write  ").title == "write"
    for bad in ("", "   "):
        with pytest.raises(ValidationError):
            TaskIn(title=bad)
    with pytest.raises(ValidationError):
        TaskIn(title="x" * 201)


def test_priority_bounds() -> None:
    assert TaskIn(title="a").priority == 2
    for ok in (1, 3):
        assert TaskIn(title="a", priority=ok).priority == ok
    for bad in (0, 4):
        with pytest.raises(ValidationError):
            TaskIn(title="a", priority=bad)


def test_notes_length() -> None:
    assert TaskIn(title="a", notes="n" * 2000).notes is not None
    with pytest.raises(ValidationError):
        TaskIn(title="a", notes="n" * 2001)


@pytest.mark.parametrize("bad", ["a\0b", "a\ud800b"])
def test_text_the_database_cannot_store_is_refused(bad: str) -> None:
    for fields in ({"title": bad}, {"title": "a", "notes": bad}):
        with pytest.raises(ValidationError):
            TaskIn.model_validate(fields)
