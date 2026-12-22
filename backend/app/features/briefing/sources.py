"""What a run reads from the app's own database."""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.app.features.briefing.schema import TaskInput
from backend.app.features.preferences.repo import texts
from backend.app.features.tasks.repo import list_open_tasks


async def open_tasks(sessions: async_sessionmaker[AsyncSession]) -> list[TaskInput]:
    async with sessions() as session:
        return [
            TaskInput(
                id=str(task.id),
                title=task.title,
                notes=task.notes or "",
                due_date=task.due_date,
                priority=task.priority,
            )
            for task in await list_open_tasks(session)
        ]


async def wishes(sessions: async_sessionmaker[AsyncSession]) -> list[str]:
    async with sessions() as session:
        return await texts(session)
