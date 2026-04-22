"""Repository for scheduled task management."""

from datetime import datetime, timezone
from uuid import UUID

from fastapi import Depends
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from foundation.database import get_db
from foundation.models.scheduled_task import ScheduledTask


class ScheduledTaskRepository:
    def __init__(self, session: AsyncSession = Depends(get_db)):
        self.session = session

    async def create(
        self,
        agent_name: str,
        description: str,
        task_type: str = "one_shot",
        schedule_cron: str | None = None,
        next_run_at: datetime | None = None,
        payload: dict | None = None,
    ) -> ScheduledTask:
        task = ScheduledTask(
            agent_name=agent_name,
            description=description,
            task_type=task_type,
            schedule_cron=schedule_cron,
            next_run_at=next_run_at,
            payload=payload,
            status="pending",
        )
        self.session.add(task)
        await self.session.commit()
        await self.session.refresh(task)
        return task

    async def get_due_tasks(self) -> list[ScheduledTask]:
        now = datetime.now(timezone.utc)
        stmt = (
            select(ScheduledTask)
            .where(
                ScheduledTask.status == "pending",
                ScheduledTask.next_run_at <= now,
            )
            .order_by(ScheduledTask.next_run_at)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def list_for_agent(self, agent_name: str, status: str | None = None) -> list[ScheduledTask]:
        stmt = select(ScheduledTask).where(ScheduledTask.agent_name == agent_name)
        if status:
            stmt = stmt.where(ScheduledTask.status == status)
        stmt = stmt.order_by(ScheduledTask.created_at.desc())
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def update_status(self, task_id: UUID, status: str) -> None:
        await self.session.execute(
            update(ScheduledTask)
            .where(ScheduledTask.id == task_id)
            .values(status=status, updated_at=datetime.now(timezone.utc))
        )
        await self.session.commit()
