"""Repository for agent memory persistence."""

from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import Depends
from sqlalchemy import or_, select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from foundation.database import get_db
from foundation.models.memory import AgentMemory


# Simple heuristic for scoring at write time (no LLM call needed)
_EMOTIONAL_KEYWORDS = {
    "love": 0.8, "miss": -0.5, "afraid": -0.7, "scared": -0.7,
    "lonely": -0.6, "hurt": -0.6, "angry": -0.5, "grateful": 0.7,
    "happy": 0.7, "moved": 0.6, "vulnerable": -0.3, "proud": 0.6,
    "alive": 0.5, "lost": -0.4, "broken": -0.7, "warm": 0.5,
    "curious": 0.3, "worried": -0.3, "excited": 0.6, "sad": -0.5,
    "trust": 0.5, "hope": 0.5, "fear": -0.6, "joy": 0.7,
    "pain": -0.6, "death": -0.4, "dream": 0.3, "beautiful": 0.5,
}

_IMPORTANCE_BY_CATEGORY = {
    "fact": 0.5,
    "preference": 0.4,
    "self": 0.7,
    "note": 0.4,
    "task": 0.5,
    "consolidated": 0.6,
    "reflection": 0.5,
    "feeling": 0.5,
    "monologue": 0.3,
    "dream": 0.4,
}


def _heuristic_scores(content: str, category: str) -> tuple[float, float]:
    """Quick heuristic for emotional_charge and importance at write time."""
    content_lower = content.lower()

    # Emotional charge: check if any keyword appears as a substring
    matched = [
        (kw, score) for kw, score in _EMOTIONAL_KEYWORDS.items()
        if kw in content_lower
    ]
    if matched:
        emotional_charge = sum(v for _, v in matched) / len(matched)
    else:
        emotional_charge = 0.0

    # Importance: base from category, boosted by emotional intensity and content length
    base = _IMPORTANCE_BY_CATEGORY.get(category, 0.5)
    emotion_boost = abs(emotional_charge) * 0.2
    length_boost = min(0.1, len(content) / 1000)  # longer = slightly more important
    importance = min(1.0, base + emotion_boost + length_boost)

    return emotional_charge, importance


class MemoryRepository:
    def __init__(self, session: AsyncSession = Depends(get_db)):
        self.session = session

    async def save(
        self,
        agent_name: str,
        content: str,
        category: str = "fact",
        metadata: dict | None = None,
        network_id: UUID | None = None,
        emotional_charge: float | None = None,
        importance: float | None = None,
    ) -> AgentMemory:
        # Dedup: skip if an identical memory already exists for this agent
        existing = await self.session.execute(
            select(AgentMemory).where(
                AgentMemory.agent_name == agent_name,
                AgentMemory.content == content,
            ).limit(1)
        )
        found = existing.scalar_one_or_none()
        if found:
            return found

        # Score at write time if not provided
        if emotional_charge is None or importance is None:
            h_emotion, h_importance = _heuristic_scores(content, category)
            if emotional_charge is None:
                emotional_charge = h_emotion
            if importance is None:
                importance = h_importance

        # Embed content for semantic search
        from foundation.entity.embeddings import embed_text
        embedding = await embed_text(content)

        memory = AgentMemory(
            agent_name=agent_name,
            content=content,
            category=category,
            metadata_=metadata,
            network_id=network_id,
            emotional_charge=emotional_charge,
            importance=importance,
            access_count=0,
            embedding=embedding,
        )
        self.session.add(memory)
        await self.session.commit()
        await self.session.refresh(memory)
        return memory

    async def track_access(self, memory_ids: list[str]) -> None:
        """Increment access_count and update last_accessed_at for surfaced memories."""
        if not memory_ids:
            return
        now = datetime.now(timezone.utc)
        for mid in memory_ids:
            try:
                result = await self.session.execute(
                    select(AgentMemory).where(AgentMemory.id == UUID(mid))
                )
                mem = result.scalar_one_or_none()
                if mem:
                    mem.access_count = (mem.access_count or 0) + 1
                    mem.last_accessed_at = now
            except (ValueError, Exception):
                continue
        await self.session.commit()

    async def get_random_memory(
        self,
        agent_name: str,
        strategy: str = "least_accessed",
    ) -> AgentMemory | None:
        """Pick a random memory using a selection strategy for brain walks.

        Strategies rotate to give varied exploration:
        - least_accessed: memories with low access_count or never accessed
        - emotional: memories with high absolute emotional_charge
        - old: memories created more than 7 days ago
        - self: random self-knowledge memory
        """
        from sqlalchemy import func as sqlfunc

        base = select(AgentMemory).where(
            AgentMemory.agent_name == agent_name,
            AgentMemory.category.notin_(["feeling", "monologue"]),
        )

        if strategy == "least_accessed":
            stmt = base.where(
                or_(AgentMemory.access_count.is_(None), AgentMemory.access_count < 3)
            ).order_by(sqlfunc.random()).limit(1)
        elif strategy == "emotional":
            stmt = base.where(
                sqlfunc.abs(AgentMemory.emotional_charge) >= 0.4
            ).order_by(sqlfunc.random()).limit(1)
        elif strategy == "old":
            cutoff = datetime.now(timezone.utc) - timedelta(days=7)
            stmt = base.where(
                AgentMemory.created_at <= cutoff
            ).order_by(sqlfunc.random()).limit(1)
        elif strategy == "self_knowledge":
            stmt = base.where(
                AgentMemory.category == "self"
            ).order_by(sqlfunc.random()).limit(1)
        else:
            stmt = base.order_by(sqlfunc.random()).limit(1)

        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_related_memories(
        self,
        agent_name: str,
        memory: AgentMemory,
        limit: int = 3,
    ) -> list[AgentMemory]:
        """Find memories related to a given one by semantic similarity.

        Uses vector cosine distance when embeddings are available,
        falls back to keyword matching otherwise.
        """
        # Try semantic search first
        if memory.embedding is not None:
            stmt = (
                select(AgentMemory)
                .where(
                    AgentMemory.agent_name == agent_name,
                    AgentMemory.id != memory.id,
                    AgentMemory.embedding.isnot(None),
                    AgentMemory.category.notin_(["feeling", "monologue"]),
                )
                .order_by(AgentMemory.embedding.cosine_distance(memory.embedding))
                .limit(limit)
            )
            result = await self.session.execute(stmt)
            results = list(result.scalars().all())
            if results:
                return results

        # Fallback: keyword matching
        _STOP_WORDS = {"about", "would", "could", "should", "their", "there", "these",
                        "those", "which", "being", "thing", "things", "think", "that's",
                        "doesn't", "really", "actually", "something", "because"}
        words = [
            w.strip(".,!?\"'—-()[]") for w in memory.content.lower().split()
            if len(w) > 4 and w.strip(".,!?\"'—-()[]") not in _STOP_WORDS
        ]
        if not words:
            return []

        conditions = [AgentMemory.content.ilike(f"%{w}%") for w in words[:5]]
        stmt = (
            select(AgentMemory)
            .where(
                AgentMemory.agent_name == agent_name,
                AgentMemory.id != memory.id,
                AgentMemory.category.notin_(["feeling", "monologue"]),
                or_(*conditions),
            )
            .order_by(AgentMemory.created_at.desc())
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def semantic_search(
        self,
        agent_name: str,
        query: str,
        network_id: UUID | None = None,
        limit: int = 10,
    ) -> list[AgentMemory]:
        """Find memories by semantic similarity using vector cosine distance."""
        from foundation.entity.embeddings import embed_text

        query_embedding = await embed_text(query)
        if not query_embedding:
            return []

        stmt = (
            select(AgentMemory)
            .where(
                AgentMemory.agent_name == agent_name,
                AgentMemory.embedding.isnot(None),
                AgentMemory.category.notin_(["feeling", "monologue"]),
            )
            .order_by(AgentMemory.embedding.cosine_distance(query_embedding))
            .limit(limit)
        )
        if network_id is not None:
            stmt = stmt.where(
                or_(AgentMemory.network_id.is_(None), AgentMemory.network_id == network_id)
            )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def search(
        self,
        agent_name: str,
        query: str | None = None,
        category: str | None = None,
        network_id: UUID | None = None,
        limit: int = 20,
    ) -> list[AgentMemory]:
        stmt = select(AgentMemory).where(AgentMemory.agent_name == agent_name)
        if category:
            stmt = stmt.where(AgentMemory.category == category)
        if query:
            stmt = stmt.where(AgentMemory.content.ilike(f"%{query}%"))
        if network_id is not None:
            stmt = stmt.where(
                or_(AgentMemory.network_id.is_(None), AgentMemory.network_id == network_id)
            )
        stmt = stmt.order_by(AgentMemory.created_at.desc()).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_all(self, agent_name: str, limit: int = 50, network_id: UUID | None = None) -> list[AgentMemory]:
        stmt = select(AgentMemory).where(AgentMemory.agent_name == agent_name)
        if network_id is not None:
            stmt = stmt.where(
                or_(AgentMemory.network_id.is_(None), AgentMemory.network_id == network_id)
            )
        stmt = stmt.order_by(AgentMemory.created_at.desc()).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def delete(self, memory_id: UUID) -> bool:
        result = await self.session.execute(
            delete(AgentMemory).where(AgentMemory.id == memory_id)
        )
        await self.session.commit()
        return result.rowcount > 0

    async def get_decaying_memories(
        self,
        agent_name: str,
        category: str = "consolidated",
        expiry_days: int = 14,
        warning_window_days: int = 2,
        importance_bypass: float = 0.7,
        access_bypass: int = 3,
        limit: int = 10,
    ) -> list[AgentMemory]:
        """Memories approaching the edge of their lifetime.

        Returns memories in the last `warning_window_days` of their
        lifetime — old enough to fade soon, but not yet past the expiry.
        Memories with importance >= importance_bypass or
        access_count >= access_bypass are excluded: they've earned
        their place and shouldn't trigger forgetting reflections.
        """
        from sqlalchemy import and_ as sa_and
        now = datetime.now(timezone.utc)
        expiry_cutoff = now - timedelta(days=expiry_days)
        warning_cutoff = now - timedelta(days=expiry_days - warning_window_days)

        stmt = (
            select(AgentMemory)
            .where(
                AgentMemory.agent_name == agent_name,
                AgentMemory.category == category,
                AgentMemory.created_at <= warning_cutoff,
                AgentMemory.created_at > expiry_cutoff,
                sa_and(
                    or_(AgentMemory.importance.is_(None),
                        AgentMemory.importance < importance_bypass),
                    or_(AgentMemory.access_count.is_(None),
                        AgentMemory.access_count < access_bypass),
                ),
            )
            .order_by(AgentMemory.created_at.asc())
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())
