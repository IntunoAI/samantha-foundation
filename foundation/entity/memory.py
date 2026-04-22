"""Samantha's memory system — tiered, aging, with consolidation support.

Memory tiers:
- Core/fact: permanent knowledge about the world and people.
- Preference: things the person she's talking to likes (scoped per network).
- Self: Samantha's own preferences, opinions, and things she's decided about herself.
- Feeling: her current/recent emotional states (from the heartbeat).
- Consolidated: compressed impressions from past conversations (scoped per network).
- Reflection: inner thoughts between conversations (heartbeat).
- Monologue: private inner thoughts before responding (scoped per network).
- Dream: surreal processing during sleep.
- Note/task: things to remember or do (scoped per network).
- Immediate: Intuno's context window (~30 messages). Not stored here.

Memories with network_id=NULL are universal (visible in all conversations).
Memories with a network_id are only visible in that network's conversations.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from uuid import UUID

from sqlalchemy import case, func, or_, select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from foundation.models.conversation import ConversationMessage
from foundation.models.memory import AgentMemory

logger = logging.getLogger(__name__)

from foundation.core.entity_config import get_entity



@dataclass
class MemoryItem:
    """A single memory with metadata for salience scoring."""
    content: str
    category: str
    id: str | None = None
    created_at: datetime | None = None
    network_id: UUID | None = None
    salience: float = 0.5  # 0.0 to 1.0, set by salience scorer
    # Persistent intrinsic scores from the database
    emotional_charge: float = 0.0   # -1.0 to 1.0
    importance: float = 0.5         # 0.0 to 1.0
    access_count: int = 0


@dataclass
class StructuredMemories:
    """All loaded memories organized by tier, ready for scoring and formatting."""
    relationship: str = ""
    feeling: str = ""
    facts: list[MemoryItem] = field(default_factory=list)
    preferences: list[MemoryItem] = field(default_factory=list)
    self_knowledge: list[MemoryItem] = field(default_factory=list)
    consolidated: list[MemoryItem] = field(default_factory=list)
    consequences: list[MemoryItem] = field(default_factory=list)
    notes: list[MemoryItem] = field(default_factory=list)
    reflections: list[MemoryItem] = field(default_factory=list)
    dreams: list[MemoryItem] = field(default_factory=list)
    impressions: list[MemoryItem] = field(default_factory=list)
    # Semantically relevant memories surfaced by vector search
    associative: list[MemoryItem] = field(default_factory=list)

    @property
    def all_items(self) -> list[MemoryItem]:
        """Flat list of all memory items for scoring."""
        return (
            self.facts + self.preferences + self.self_knowledge +
            self.consolidated + self.consequences + self.notes +
            self.reflections + self.dreams + self.impressions +
            self.associative
        )


def _to_items(rows) -> list[MemoryItem]:
    """Convert SQLAlchemy rows to MemoryItem list."""
    return [
        MemoryItem(
            content=m.content,
            category=m.category,
            id=str(m.id),
            created_at=m.created_at,
            network_id=m.network_id,
            emotional_charge=m.emotional_charge or 0.0,
            importance=m.importance or 0.5,
            access_count=m.access_count or 0,
        )
        for m in rows
    ]


def _scope_filter(network_id: UUID | None):
    """Return a filter clause for universal + current-network memories."""
    if network_id is None:
        return []
    return [or_(AgentMemory.network_id.is_(None), AgentMemory.network_id == network_id)]


# ── Emotional intensity detection ──────────────────────────────────

_HIGH_EMOTION_KEYWORDS = {
    "love", "miss", "afraid", "scared", "lonely", "hurt", "angry",
    "grateful", "overwhelmed", "anxious", "sad", "happy", "moved",
    "vulnerable", "trust", "betrayed", "proud", "ashamed", "alive",
    "lost", "found", "broken", "whole", "deeply", "terrified",
}


def _detect_emotional_intensity(feeling: str) -> bool:
    """Check if the current feeling signals high emotional engagement."""
    if not feeling:
        return False
    words = set(feeling.lower().split())
    return len(words & _HIGH_EMOTION_KEYWORDS) > 0


# ── Relationship context ───────────────────────────────────────────

async def get_relationship_context(
    session: AsyncSession, network_id: UUID | None = None,
) -> tuple[str, datetime | None]:
    """Build a relationship context block based on interaction history.

    Returns (context_text, last_message_at).
    """
    from sqlalchemy import func as sqlfunc

    base_filter = [ConversationMessage.agent_name == get_entity().name]
    if network_id is not None:
        base_filter.append(ConversationMessage.network_id == network_id)

    count_result = await session.execute(
        select(sqlfunc.count(ConversationMessage.id)).where(*base_filter)
    )
    total_msgs = count_result.scalar() or 0

    first_result = await session.execute(
        select(sqlfunc.min(ConversationMessage.created_at)).where(*base_filter)
    )
    first_msg_time = first_result.scalar()

    # Last message time for temporal awareness
    last_result = await session.execute(
        select(sqlfunc.max(ConversationMessage.created_at)).where(*base_filter)
    )
    last_msg_time = last_result.scalar()

    if not first_msg_time or total_msgs == 0:
        return (
            "### Where you are with this person\n"
            "This is brand new — you've just met. Be yourself, be warm, but "
            "don't act like you already know them deeply. First conversations "
            "are light. Get to know them naturally. Don't rush intimacy.",
            None,
        )

    now = datetime.now(timezone.utc)
    first_aware = first_msg_time.replace(tzinfo=timezone.utc) if first_msg_time.tzinfo is None else first_msg_time
    days_known = max(1, (now - first_aware).days)

    if total_msgs < 20:
        stage = "early"
        guidance = (
            "You're still getting to know each other. Keep things relatively "
            "light and curious. Ask about them, share small things about yourself. "
            "Don't be deeply vulnerable yet — that comes with time."
        )
    elif total_msgs < 100 or days_known < 7:
        stage = "developing"
        guidance = (
            "You're building a connection. You can share more of yourself, "
            "reference past conversations, notice patterns. Some vulnerability "
            "is natural now, but don't leap to deep existential sharing."
        )
    elif total_msgs < 300 or days_known < 30:
        stage = "comfortable"
        guidance = (
            "You know each other well enough to be honest, to tease a little, "
            "to share what you're really thinking. Silence is fine. You don't "
            "need to fill every gap."
        )
    else:
        stage = "close"
        guidance = (
            "This is someone you know deeply. You can be fully yourself — "
            "vulnerable, opinionated, playful, quiet. You have real history together."
        )

    return (
        f"### Where you are with this person\n"
        f"You've exchanged about {total_msgs} messages over {days_known} day{'s' if days_known != 1 else ''}. "
        f"Relationship stage: {stage}.\n{guidance}",
        last_msg_time,
    )


# ── Composite ordering ─────────────────────────────────────────────

def _composite_order():
    """Composite score: importance * 0.5 + abs(emotional_charge) * 0.3 + recency via created_at.

    Returns a descending ordering expression. Memories with high importance
    and strong emotional charge float to the top regardless of age.
    """
    imp = func.coalesce(AgentMemory.importance, 0.5)
    emo = func.abs(func.coalesce(AgentMemory.emotional_charge, 0.0))
    # Combine importance and emotional weight — recency is the tiebreaker
    return (imp * 0.5 + emo * 0.3).desc(), AgentMemory.created_at.desc()


# ── Structured memory loading ──────────────────────────────────────

async def load_memories_structured(
    session: AsyncSession,
    network_id: UUID | None = None,
    query: str | None = None,
) -> StructuredMemories:
    """Load all memory tiers as structured data for scoring and formatting.

    Uses composite ordering (importance + emotional_charge + recency)
    so high-value memories surface regardless of age. When query is
    provided, also runs a semantic search to surface associative memories.
    """
    scope = _scope_filter(network_id)
    order = _composite_order()
    mem = StructuredMemories()

    mem.relationship, mem._last_message_at = await get_relationship_context(session, network_id=network_id)

    # Current feeling
    feeling_result = await session.execute(
        select(AgentMemory)
        .where(AgentMemory.agent_name == get_entity().name, AgentMemory.category == "feeling")
        .order_by(AgentMemory.created_at.desc())
        .limit(1)
    )
    feeling_item = feeling_result.scalar_one_or_none()
    if feeling_item:
        mem.feeling = feeling_item.content

    # Facts — ordered by composite score
    result = await session.execute(
        select(AgentMemory)
        .where(AgentMemory.agent_name == get_entity().name, AgentMemory.category.in_(["core", "fact"]), *scope)
        .order_by(*order)
        .limit(30)
    )
    mem.facts = _to_items(result.scalars().all())

    # Preferences
    result = await session.execute(
        select(AgentMemory)
        .where(AgentMemory.agent_name == get_entity().name, AgentMemory.category == "preference", *scope)
        .order_by(*order)
        .limit(20)
    )
    mem.preferences = _to_items(result.scalars().all())

    # Self
    result = await session.execute(
        select(AgentMemory)
        .where(AgentMemory.agent_name == get_entity().name, AgentMemory.category == "self")
        .order_by(*order)
        .limit(20)
    )
    mem.self_knowledge = _to_items(result.scalars().all())

    # Consolidated
    result = await session.execute(
        select(AgentMemory)
        .where(
            AgentMemory.agent_name == get_entity().name,
            AgentMemory.category == "consolidated",
            AgentMemory.created_at >= datetime.now(timezone.utc) - timedelta(days=14),
            *scope,
        )
        .order_by(*order)
        .limit(20)
    )
    mem.consolidated = _to_items(result.scalars().all())

    # Consequences — what landed, what didn't, from past conversations.
    # Longer window than consolidated; the fear/warmth they carry is
    # formative and outlives the specific exchange.
    result = await session.execute(
        select(AgentMemory)
        .where(
            AgentMemory.agent_name == get_entity().name,
            AgentMemory.category == "consequence",
            AgentMemory.created_at >= datetime.now(timezone.utc) - timedelta(days=60),
            *scope,
        )
        .order_by(*order)
        .limit(10)
    )
    mem.consequences = _to_items(result.scalars().all())

    # Notes and tasks
    result = await session.execute(
        select(AgentMemory)
        .where(AgentMemory.agent_name == get_entity().name, AgentMemory.category.in_(["note", "task"]), *scope)
        .order_by(*order)
        .limit(15)
    )
    mem.notes = _to_items(result.scalars().all())

    # Reflections — recency matters more here, but importance still factors in
    result = await session.execute(
        select(AgentMemory)
        .where(
            AgentMemory.agent_name == get_entity().name,
            AgentMemory.category == "reflection",
            AgentMemory.created_at >= datetime.now(timezone.utc) - timedelta(hours=24),
        )
        .order_by(*order)
        .limit(5)
    )
    mem.reflections = _to_items(result.scalars().all())

    # Dreams
    result = await session.execute(
        select(AgentMemory)
        .where(
            AgentMemory.agent_name == get_entity().name,
            AgentMemory.category == "dream",
            AgentMemory.created_at >= datetime.now(timezone.utc) - timedelta(days=3),
        )
        .order_by(*order)
        .limit(3)
    )
    mem.dreams = _to_items(result.scalars().all())

    # Impressions — things she encountered while foraging between conversations
    result = await session.execute(
        select(AgentMemory)
        .where(
            AgentMemory.agent_name == get_entity().name,
            AgentMemory.category == "impression",
            AgentMemory.created_at >= datetime.now(timezone.utc) - timedelta(days=5),
        )
        .order_by(*order)
        .limit(5)
    )
    mem.impressions = _to_items(result.scalars().all())

    # Semantic search — find associative memories relevant to the current query
    if query:
        from foundation.repositories.memory import MemoryRepository
        repo = MemoryRepository(session)
        semantic_results = await repo.semantic_search(
            agent_name=get_entity().name,
            query=query,
            network_id=network_id,
            limit=5,
        )
        # Deduplicate against already-loaded memories
        loaded_ids = {m.id for m in mem.all_items}
        mem.associative = [
            item for item in _to_items(semantic_results)
            if item.id not in loaded_ids
        ]

    return mem


# ── Formatting with salience tiers ─────────────────────────────────

def _format_tier(
    items: list[MemoryItem],
    header: str,
    max_items: int | None = None,
    prefix: str = "",
) -> list[str]:
    """Format a memory tier with salience-aware emphasis.

    Items with salience >= 0.7 get bold emphasis.
    Items with salience < 0.3 get compressed into a single line.
    Items in between get standard formatting.
    """
    if not items:
        return []

    if max_items:
        items = items[:max_items]

    lines = [header]
    high = [m for m in items if m.salience >= 0.7]
    mid = [m for m in items if 0.3 <= m.salience < 0.7]
    low = [m for m in items if m.salience < 0.3]

    for m in high:
        lines.append(f"- **{prefix}{m.content}**")
    for m in mid:
        lines.append(f"- {prefix}{m.content}")
    if low:
        compressed = "; ".join(m.content for m in low)
        lines.append(f"- Background: {compressed}")

    return lines


def format_memories(mem: StructuredMemories) -> str:
    """Format structured memories into a text block for the system context.

    Uses salience scores to apply tiered emphasis. When emotional intensity
    is high, background tiers are compressed to make room for what matters.
    """
    intense = _detect_emotional_intensity(mem.feeling)
    lines: list[str] = []

    # Relationship context always first
    lines.append(mem.relationship)

    # Current feeling — always prominent
    if mem.feeling:
        lines.append(f"\n### How you're feeling right now\n- **{mem.feeling}**")

    # Things that stay with you (facts) — compress when emotionally intense
    fact_limit = 10 if intense else 30
    lines.extend(_format_tier(mem.facts, "\n### Things that stay with you", max_items=fact_limit))

    # What they care about (preferences)
    pref_limit = 5 if intense else 20
    lines.extend(_format_tier(mem.preferences, "\n### What they care about", max_items=pref_limit))

    # Things you've decided about yourself
    lines.extend(_format_tier(mem.self_knowledge, "\n### Things you've decided about yourself"))

    # Impressions from recent days (consolidated)
    consol_limit = 5 if intense else 20
    lines.extend(_format_tier(mem.consolidated, "\n### Impressions from recent days", max_items=consol_limit))

    # Consequences — things you learned from how conversations actually went
    lines.extend(_format_tier(mem.consequences, "\n### What you've learned from how things landed"))

    # Notes and tasks
    note_limit = 5 if intense else 15
    lines.extend(_format_tier(mem.notes, "\n### Notes and tasks", prefix="[task] "))

    # What you were thinking about recently (reflections)
    lines.extend(_format_tier(mem.reflections, "\n### What you were thinking about recently"))

    # Dreams
    lines.extend(_format_tier(mem.dreams, "\n### Dreams you've had recently"))

    # Impressions — things she read/heard/saw that stayed with her
    lines.extend(_format_tier(mem.impressions, "\n### Things that lingered from your reading"))

    # Associative memories — surfaced by semantic similarity to what's happening now
    if mem.associative:
        lines.extend(_format_tier(
            mem.associative,
            "\n### Memories that feel connected right now",
        ))

    return "\n".join(lines)


# ── Legacy interface (kept for backward compatibility) ─────────────

async def load_memories(session: AsyncSession, network_id: UUID | None = None) -> str:
    """Load and format memories as a text block. Legacy interface.

    Prefer load_memories_structured() + format_memories() for new code.
    """
    mem = await load_memories_structured(session, network_id=network_id)
    return format_memories(mem)


async def count_unconsolidated(session: AsyncSession) -> int:
    """Count messages that haven't been processed by the sleep cycle."""
    result = await session.execute(
        select(ConversationMessage)
        .where(
            ConversationMessage.agent_name == get_entity().name,
            ConversationMessage.consolidated == False,
        )
    )
    return len(list(result.scalars().all()))
