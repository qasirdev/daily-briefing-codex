"""The owner's preferences (spec 011)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.features.preferences import repo
from backend.app.features.preferences.schemas import PreferenceIn, PreferenceOut
from backend.app.features.web.auth import changes, get_session

router = APIRouter(prefix="/api/preferences")
Session = Annotated[AsyncSession, Depends(get_session)]


@router.get("")
async def list_all(session: Session) -> list[PreferenceOut]:
    return [PreferenceOut.model_validate(row) for row in await repo.list_preferences(session)]


@router.post("", status_code=201, dependencies=changes)
async def add(data: PreferenceIn, session: Session) -> PreferenceOut:
    added = await repo.add_preference(session, data)
    if added is None:
        raise HTTPException(409, "preferences_full")
    result = PreferenceOut.model_validate(added[0])
    await session.commit()
    return result


@router.delete("/{preference_id}", status_code=204, dependencies=changes)
async def remove(preference_id: uuid.UUID, session: Session) -> Response:
    if not await repo.delete_preference(session, preference_id):
        raise HTTPException(404)
    await session.commit()
    return Response(status_code=204)
