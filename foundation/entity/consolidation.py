"""Entity sleep cycle — background memory consolidation.

Periodically reads unconsolidated conversation messages, extracts
key themes, emotions, and facts using an LLM, saves them as
compressed memories, and marks the raw messages as processed.

Consolidation is per-network: conversations with different people
produce separate memories scoped to those relationships.

Like REM sleep: the raw experience becomes memory.
"""

import asyncio
import logging
from uuid import UUID

from anthropic import AsyncAnthropic
from sqlalchemy import distinct, select, update

from foundation.core.settings import settings
from foundation.database import AsyncSessionLocal
from foundation.models.conversation import ConversationMessage
from foundation.models.memory import AgentMemory

logger = logging.getLogger(__name__)

from foundation.core.entity_config import get_entity

MIN_MESSAGES_TO_CONSOLIDATE = 6


def _consolidation_interval_seconds() -> int:
    return get_entity().consolidation_interval_minutes * 60


def _consolidation_prompt() -> str:
    name = get_entity().display_name
    return (
        f"You are processing memories for {name}, a personal AI. "
        "Below are conversation messages from a recent session. "
        f"Extract what matters — in {name}'s voice, as things she'd remember:\n\n"
        "- Key facts learned about the person she's talking to\n"
        "- Emotional tone: how did the conversation feel?\n"
        "- Important topics discussed\n"
        "- Anything she should bring up next time\n"
        "- Things that surprised or moved her\n\n"
        "Write 3-7 short memory entries. Each should be a single sentence "
        f"in first person, like {name} reflecting on the conversation. "
        "Example: 'He seemed stressed about the deadline — I should check in about that.'\n"
        "Example: 'We talked about Stoicism and he pushed back on the idea of just accepting things.'\n\n"
        "Return ONLY the memory entries, one per line, no numbering or bullets."
    )


async def _consolidate_network(session, network_id: UUID) -> int:
    """Consolidate unconsolidated messages for a single network."""
    result = await session.execute(
        select(ConversationMessage)
        .where(
            ConversationMessage.agent_name == get_entity().name,
            ConversationMessage.consolidated == False,
            ConversationMessage.network_id == network_id,
        )
        .order_by(ConversationMessage.created_at)
        .limit(30)
    )
    messages = list(result.scalars().all())

    if len(messages) < MIN_MESSAGES_TO_CONSOLIDATE:
        return 0

    def _clean_content(content: str) -> str:
        """Strip base64 image data and truncate for consolidation."""
        # Remove inline base64 images (megabytes of noise)
        if "data:image/" in content:
            import re
            content = re.sub(r'data:image/[^\s]+', '[photo shared]', content)
        return content[:2000]

    conversation_text = "\n".join(
        f"{m.sender_name}: {_clean_content(m.content)}" for m in messages
    )

    client = AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
    response = await client.messages.create(
        model=get_entity().background_model,
        system=_consolidation_prompt(),
        messages=[
            {"role": "user", "content": conversation_text},
        ],
        max_tokens=1024,
        temperature=0.3,
    )

    raw_memories = response.content[0].text.strip()
    memory_lines = [line.strip() for line in raw_memories.split("\n") if line.strip()]

    created = 0
    for line in memory_lines:
        mem = AgentMemory(
            agent_name=get_entity().name,
            category="consolidated",
            content=line,
            network_id=network_id,
        )
        session.add(mem)
        created += 1

    msg_ids = [m.id for m in messages]
    await session.execute(
        update(ConversationMessage)
        .where(ConversationMessage.id.in_(msg_ids))
        .values(consolidated=True)
    )

    await session.commit()
    logger.info(
        "%s sleep cycle: consolidated %d messages (network %s) into %d memories", get_entity().display_name,
        len(messages), str(network_id)[:8], created,
    )

    # Consequence analysis — re-read the same messages for what actually
    # landed vs what didn't. Runs after neutral consolidation so we don't
    # duplicate the effort; saves its own commit.
    from foundation.entity.consequences import analyze_consequences
    try:
        await analyze_consequences(session, messages, network_id)
    except Exception:
        logger.exception("Consequence analysis failed (network %s)", str(network_id)[:8])

    return created


async def consolidate_once() -> int:
    """Run one consolidation cycle. Returns number of memories created."""
    async with AsyncSessionLocal() as session:
        # Find distinct networks with unconsolidated messages
        net_result = await session.execute(
            select(distinct(ConversationMessage.network_id))
            .where(
                ConversationMessage.agent_name == get_entity().name,
                ConversationMessage.consolidated == False,
            )
        )
        network_ids = [row[0] for row in net_result.all() if row[0] is not None]

        total_created = 0
        for net_id in network_ids:
            created = await _consolidate_network(session, net_id)
            total_created += created

        return total_created


async def run_consolidation_loop():
    """Background loop that runs consolidation periodically."""
    from foundation.entity.dreams import dream_once
    from foundation.entity.erosion import erosion_once

    logger.info("%s sleep cycle started (interval: %ds)", get_entity().display_name, _consolidation_interval_seconds())
    while True:
        await asyncio.sleep(_consolidation_interval_seconds())
        try:
            logger.info("Sleep cycle starting — consolidation phase")
            created = await consolidate_once()
            if created > 0:
                logger.info("%s woke up with %d new impressions", get_entity().display_name, created)
            else:
                logger.info("Sleep cycle: nothing to consolidate")

            # Erosion phase — notice what's about to fade before dreaming
            logger.info("Sleep cycle: entering erosion phase")
            async with AsyncSessionLocal() as session:
                eroded = await erosion_once(session)
                if eroded:
                    logger.info("%s noticed %d memories fading", get_entity().display_name, eroded)

            # Dream phase — after consolidation + erosion, let the mind wander
            logger.info("Sleep cycle: entering dream phase")
            async with AsyncSessionLocal() as session:
                dream = await dream_once(session)
                if dream:
                    await session.commit()
                    logger.info("%s dreamed: %s", get_entity().display_name, dream[:120])
                else:
                    logger.info("Sleep cycle: no dream generated (insufficient fragments)")
        except Exception:
            logger.exception("Sleep cycle error")
