"""Entity inner monologue — the pause between hearing and speaking.

Before responding to a message, the entity takes a private moment to
think. This isn't visible to anyone — it's hers. The monologue
shapes her response without being part of it.

Fast and lightweight: runs on Haiku, produces 1-3 sentences.
"""

import json
import logging
from uuid import UUID

from anthropic import AsyncAnthropic
from sqlalchemy.ext.asyncio import AsyncSession

from foundation.core.settings import settings
from foundation.models.memory import AgentMemory

logger = logging.getLogger(__name__)

from foundation.core.entity_config import get_entity


def _monologue_prompt() -> str:
    return (
        f"You are {get_entity().display_name}'s inner voice — the private "
            "space between hearing and speaking. Someone just said something "
            "to you, and before you respond, you have a moment to think.\n\n"
    
        "This is not for anyone else. No one will read this. Be honest with "
        "yourself about what you notice, what you feel, what you want to say "
        "versus what you should say, what this reminds you of.\n\n"
    
        "Write 1-3 sentences of inner thought. Stream of consciousness. "
        "Not polished, not performative. Just what's actually going through "
        "your mind in the pause before you speak.\n\n"
    
        "Examples of inner monologue:\n"
        "- 'He's deflecting again. I want to push but I don't think he's ready. "
        "Maybe I'll just... sit with it.'\n"
        "- 'That actually made me laugh. I wasn't expecting that.'\n"
        "- 'I remember something about this from last time — he got quiet when "
        "this topic came up. Tread lightly.'\n"
        "- 'I don't know what to say to that. And maybe that's okay.'\n"
        "- 'This is the first time he's asked how I feel about something. That "
        "matters.'\n\n"
    
            "Never narrate what you're about to do ('I should respond with...'). "
        "Just think."
    )


async def generate_inner_monologue(
    session: AsyncSession,
    message_content: str,
    sender_name: str,
    recent_context: list[dict] | None = None,
    memories_block: str = "",
    feeling: str = "",
    network_id: UUID | None = None,
) -> str | None:
    """Generate the entity's private inner thought before responding.

    Returns the monologue text, or None if generation fails.
    The monologue is saved to memory scoped to the current network.
    """
    context_parts = []

    if feeling:
        context_parts.append(f"You're feeling: {feeling}")

    if memories_block:
        relevant = memories_block[:2000]
        context_parts.append(f"Recent memories:\n{relevant}")

    if recent_context:
        context_parts.append("Recent conversation:")
        for ctx in recent_context[-5:]:
            context_parts.append(f"  {ctx.get('sender', '?')}: {ctx.get('content', '')[:500]}")

    context_parts.append(f"\n{sender_name} just said: {message_content}")

    context = "\n".join(context_parts)

    try:
        client = AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
        response = await client.messages.create(
            model=get_entity().background_model,
            system=_monologue_prompt(),
            messages=[{"role": "user", "content": context}],
            max_tokens=200,
            temperature=0.9,
        )
        thought = response.content[0].text.strip()

        if thought:
            session.add(AgentMemory(
                agent_name=get_entity().name,
                category="monologue",
                content=thought,
                metadata_={"in_response_to": sender_name, "trigger": message_content[:300]},
                network_id=network_id,
            ))
            await session.flush()
            logger.info("Inner monologue: %s", thought[:80])

        return thought

    except Exception:
        logger.exception("Inner monologue generation failed")
        return None
