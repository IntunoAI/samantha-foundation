"""Agent memory — persistent knowledge store per agent."""

from pgvector.sqlalchemy import Vector
from sqlalchemy import Column, DateTime, Float, Integer, String, Text, Index
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID

from foundation.models.base import BaseModel


class AgentMemory(BaseModel):
    __tablename__ = "agent_memories"

    agent_name = Column(String, nullable=False, index=True)
    category = Column(String, nullable=False, default="fact")
    content = Column(Text, nullable=False)
    metadata_ = Column("metadata", JSONB, nullable=True)
    network_id = Column(PG_UUID(as_uuid=True), nullable=True)

    # Persistent salience — how important this memory is intrinsically
    emotional_charge = Column(Float, nullable=True, default=0.0)   # -1.0 (painful) to 1.0 (warm)
    importance = Column(Float, nullable=True, default=0.5)         # 0.0 to 1.0
    access_count = Column(Integer, nullable=True, default=0)       # times recalled/surfaced
    last_accessed_at = Column(DateTime(timezone=True), nullable=True)

    # Semantic embedding for vector search (text-embedding-3-small: 1536 dims)
    embedding = Column(Vector(1536), nullable=True)

    __table_args__ = (
        Index("ix_agent_memories_agent_category", "agent_name", "category"),
        Index("ix_agent_memories_agent_network", "agent_name", "network_id"),
    )
