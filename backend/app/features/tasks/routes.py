"""The task list (spec 006)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.features.tasks import repo
from backend.app.features.tasks.schemas import TaskIn, TaskOut, TaskUpdate
from backend.app.features.web.auth import changes, get_session

router = APIRouter(prefix="/api/tasks")
Session = Annotated[AsyncSession, Depends(get_session)]


@router.get("")
async def list_all(session: Session) -> list[TaskOut]:
    return await repo.list_tasks(session)


@router.post("", status_code=201, dependencies=changes)
async def add(data: TaskIn, session: Session) -> TaskOut:
    return await repo.create_task(session, data)


@router.patch("/{task_id}", dependencies=changes)
async def edit(task_id: uuid.UUID, data: TaskUpdate, session: Session) -> TaskOut:
    """Replaces the fields; `status` changes only when given."""
    fields = TaskIn.model_validate(data.model_dump(exclude={"status"}))
    task = await repo.update_task(session, task_id, fields, data.status)
    if task is None:
        raise HTTPException(404)
    return task


@router.delete("/{task_id}", status_code=204, dependencies=changes)
async def remove(task_id: uuid.UUID, session: Session) -> Response:
    if not await repo.delete_task(session, task_id):
        raise HTTPException(404)
    return Response(status_code=204)
