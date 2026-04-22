"""Conversation message log — persistent history beyond Intuno's context window."""

from sqlalchemy import Boolean, Column, String, Text, Index
from sqlalchemy.dialects.postgresql import UUID as PG_UUID

from foundation.models.base import BaseModel


class ConversationMessage(BaseModel):
    __tablename__ = "conversation_messages"

    agent_name = Column(String, nullable=False, index=True)
    network_id = Column(PG_UUID(as_uuid=True), nullable=False)
    sender_name = Column(String, nullable=False)
    content = Column(Text, nullable=False)
    channel = Column(String, nullable=False, default="message")
    intuno_message_id = Column(PG_UUID(as_uuid=True), nullable=True)
    consolidated = Column(Boolean, nullable=False, default=False, server_default="false")

    __table_args__ = (
        Index("ix_conversation_agent_network", "agent_name", "network_id"),
    )
