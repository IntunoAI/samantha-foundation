"""Scheduled tasks — background work agents can create and the scheduler executes."""

from sqlalchemy import Column, DateTime, String, Text
from sqlalchemy.dialects.postgresql import JSONB

from foundation.models.base import BaseModel


class ScheduledTask(BaseModel):
    __tablename__ = "scheduled_tasks"

    agent_name = Column(String, nullable=False, index=True)
    task_type = Column(String, nullable=False, default="one_shot")  # one_shot, recurring
    description = Column(Text, nullable=False)
    schedule_cron = Column(String, nullable=True)  # cron expression for recurring
    next_run_at = Column(DateTime(timezone=True), nullable=True)
    payload = Column(JSONB, nullable=True)
    status = Column(String, nullable=False, default="pending")  # pending, active, completed, cancelled
