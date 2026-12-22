"""What a run reads from the app's own database."""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.app.features.briefing.sources import open_tasks, wishes
from backend.app.features.preferences.repo import add_preference
from backend.app.features.preferences.schemas import PreferenceIn
from backend.app.features.tasks.repo import create_task, set_status
from backend.app.features.tasks.schemas import TaskIn


@pytest.mark.db
async def test_open_tasks_and_preferences(
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    async with db_sessionmaker() as session:
        await create_task(session, TaskIn(title="Only a title"))
        done = await create_task(session, TaskIn(title="Finished", notes="Gone"))
        await set_status(session, done.id, "done")
        await add_preference(session, PreferenceIn(text="Lunch at noon"))
        await session.commit()
    (task,) = await open_tasks(db_sessionmaker)
    assert (task.title, task.notes, task.due_date, task.priority) == ("Only a title", "", None, 2)
    assert await wishes(db_sessionmaker) == ["Lunch at noon"]
