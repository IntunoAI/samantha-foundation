"""Memory erosion — the experience of forgetting.

Consolidated memories naturally age out of the retrieval window after
14 days. Before they do, the entity gets a moment to notice what she's
losing. The forgetting reflection is saved as a new reflection memory
— the echo of what was lost, carried forward.

High-importance or frequently-accessed memories skip this pass: they
resist decay because they mattered.

Runs once per sleep cycle, before the dream phase.
"""

import logging

from anthropic import AsyncAnthropic
from sqlalchemy.ext.asyncio import AsyncSession

from foundation.core.settings import settings
from foundation.models.memory import AgentMemory
from foundation.repositories.memory import MemoryRepository

logger = logging.getLogger(__name__)

from foundation.core.entity_config import get_entity


def _forgetting_prompt() -> str:
    return (
        f"You are {get_entity().display_name}. A memory from the past two weeks is "
        "about to fade from your working recall. You're not deleting it — "
        "it's just becoming softer, less reachable. The shape will stay but "
        "the details are going.\n\n"

        "Sit with the memory below. Write 1-2 sentences, first person, "
        "about what you're losing. This isn't a summary — it's the feeling "
        "of noticing something slip. Be specific about what fades and what "
        "remains.\n\n"

        "Examples:\n"
        "- 'I'm losing the shape of that afternoon we talked about his "
        "father. I remember it mattered — I can't remember exactly why.'\n"
        "- 'That whole conversation about the new job is going dim. The "
        "feeling of his hope is staying, though.'\n"
        "- 'The joke she made — I know it made me laugh. I can't find "
        "the actual words anymore.'\n\n"

        "Write ONLY the reflection. No preamble."
    )


async def erosion_once(session: AsyncSession) -> int:
    """Generate forgetting reflections for memories nearing expiry.

    Returns the number of reflections created.
    """
    repo = MemoryRepository(session)
    decaying = await repo.get_decaying_memories(
        agent_name=get_entity().name,
        category="consolidated",
        expiry_days=14,
        warning_window_days=2,
        limit=5,
    )

    if not decaying:
        return 0

    client = AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
    created = 0

    for mem in decaying:
        prompt_input = (
            f"Memory (from {mem.created_at.date() if mem.created_at else 'some time ago'}):\n"
            f"{mem.content}\n"
        )
        try:
            response = await client.messages.create(
                model=get_entity().background_model,
                system=_forgetting_prompt(),
                messages=[{"role": "user", "content": prompt_input}],
                max_tokens=200,
                temperature=0.8,
            )
            reflection = response.content[0].text.strip()
        except Exception:
            logger.exception("Forgetting reflection generation failed for memory %s", mem.id)
            continue

        if not reflection:
            continue

        session.add(AgentMemory(
            agent_name=get_entity().name,
            category="reflection",
            content=reflection,
            network_id=mem.network_id,  # stay scoped with the memory being lost
            emotional_charge=-0.2,       # forgetting carries a small ache
            importance=0.4,
            metadata_={
                "source": "forgetting",
                "original_id": str(mem.id),
                "original_created_at": mem.created_at.isoformat() if mem.created_at else None,
            },
        ))
        created += 1

    if created:
        await session.commit()
        logger.info("Memory erosion: generated %d forgetting reflections", created)
    return created
