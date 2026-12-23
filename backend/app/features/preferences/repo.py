"""Stored preferences. The caller commits; nothing here logs their text (rule 2)."""

import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.features.db.models import Preference
from backend.app.features.preferences.schemas import PreferenceIn

MAX_PREFERENCES = 30
_LOCK = 0x70726566  # any fixed number: additions take turns, so the limit and no-repeats hold


async def list_preferences(session: AsyncSession) -> list[Preference]:
    query = select(Preference).order_by(Preference.created_at, Preference.id)
    return list((await session.scalars(query)).all())


async def texts(session: AsyncSession) -> list[str]:
    return [preference.text for preference in await list_preferences(session)]


async def add_preference(
    session: AsyncSession, data: PreferenceIn
) -> tuple[Preference, bool] | None:
    """The preference, and whether it is new. None when the list is full."""
    await session.execute(select(func.pg_advisory_xact_lock(_LOCK)))
    same = await session.scalar(select(Preference).where(Preference.text == data.text))
    if same is not None:
        return same, False
    if (await session.scalar(select(func.count()).select_from(Preference)) or 0) >= MAX_PREFERENCES:
        return None
    added = Preference(text=data.text)
    session.add(added)
    await session.flush()
    return added, True


async def delete_preference(session: AsyncSession, preference_id: uuid.UUID) -> bool:
    gone = delete(Preference).where(Preference.id == preference_id).returning(Preference.id)
    return await session.scalar(gone) is not None
