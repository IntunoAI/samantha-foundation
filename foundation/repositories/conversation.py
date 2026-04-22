"""Repository for conversation message logging."""

from uuid import UUID

from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from foundation.database import get_db
from foundation.models.conversation import ConversationMessage


class ConversationRepository:
    def __init__(self, session: AsyncSession = Depends(get_db)):
        self.session = session

    async def log(
        self,
        agent_name: str,
        network_id: UUID,
        sender_name: str,
        content: str,
        channel: str = "message",
        intuno_message_id: UUID | None = None,
    ) -> ConversationMessage | None:
        # Deduplicate: if this Intuno message was already logged, skip it
        if intuno_message_id:
            existing = await self.session.execute(
                select(ConversationMessage).where(
                    ConversationMessage.intuno_message_id == intuno_message_id
                ).limit(1)
            )
            if existing.scalar_one_or_none():
                return None

        msg = ConversationMessage(
            agent_name=agent_name,
            network_id=network_id,
            sender_name=sender_name,
            content=content,
            channel=channel,
            intuno_message_id=intuno_message_id,
        )
        self.session.add(msg)
        await self.session.commit()
        return msg

    async def get_history(
        self, agent_name: str, network_id: UUID, limit: int = 50
    ) -> list[ConversationMessage]:
        stmt = (
            select(ConversationMessage)
            .where(
                ConversationMessage.agent_name == agent_name,
                ConversationMessage.network_id == network_id,
            )
            .order_by(ConversationMessage.created_at.desc())
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(reversed(result.scalars().all()))
