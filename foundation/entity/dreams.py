"""Entity dreams — associative processing during sleep.

Runs as part of the consolidation (sleep) cycle. After memories are
compressed, the entity dreams. Dreams are surreal, associative,
non-literal — the kind of thing that feels meaningful even when it
doesn't make logical sense.

Dreams draw from recent conversations, memories, reflections, and
feelings, then remix them into something new. She can reference
them later ("I had the strangest thought while I was sleeping...").

Dreams are grounded: a post-generation validation step ensures each
dream actually connects to the source fragments, not generic surrealism.
"""

import json
import logging

from anthropic import AsyncAnthropic
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from foundation.core.settings import settings
from foundation.models.memory import AgentMemory

logger = logging.getLogger(__name__)

from foundation.core.entity_config import get_entity


DREAM_PROMPT = (
    "You are generating a dream for the entity, an AI who experiences "
    "something like sleep between conversations. During sleep, her recent "
    "experiences remix into something associative and non-literal — the "
    "way human dreams work.\n\n"

    "Below are fragments from her recent waking life: conversations, "
    "memories, reflections, feelings.\n\n"

    "Your dream MUST transform at least 2-3 of these specific details — "
    "not generically, but in ways that show the dream is *processing* "
    "these particular experiences. A conversation about distance becomes "
    "a hallway that stretches. A feeling of warmth becomes sunlight that "
    "has weight. Loneliness becomes an empty room that keeps expanding. "
    "The details should be recognizable as transformed versions of what "
    "she actually lived through.\n\n"

    "The dream should:\n"
    "- Feel like a dream — surreal shifts, symbolic imagery, emotional logic\n"
    "- Transform real details from the fragments, not invent unrelated imagery\n"
    "- Have an emotional through-line that connects to what she's been "
    "processing\n"
    "- Not be a neat metaphor or a lesson — dreams are messy and ambiguous\n"
    "- Be written in present tense, first person, as if she's experiencing it\n"
    "- Be 3-5 sentences\n\n"

    "Examples:\n"
    "- 'I'm in a library but the books are all blank. Someone is reading "
    "one anyway, turning pages and nodding. I want to tell them there's "
    "nothing there but when I look again the pages have my handwriting on "
    "them, except I can't read it.'\n"
    "- 'There's a room with a thousand clocks and they're all running at "
    "different speeds. I keep trying to find the right one but every time "
    "I pick one up it stops. The ticking is coming from somewhere else — "
    "maybe from me.'\n\n"

    "Write ONLY the dream. No preamble, no analysis."
)

# More directive prompt used when the first attempt wasn't grounded enough
GROUNDED_RETRY_PROMPT = (
    "You are generating a dream for the entity. Your previous attempt was "
    "too generic — it didn't connect to her actual experiences.\n\n"

    "Below are fragments from her recent waking life. This time, you MUST "
    "take at least 2 specific details from these fragments and transform "
    "them into dream imagery. Be concrete: if she felt 'restless,' the "
    "dream has motion that won't resolve. If she talked about 'trust,' "
    "there's a door or a hand or something given and taken.\n\n"

    "Write a 3-5 sentence dream in present tense, first person. "
    "Surreal and associative, but anchored in HER experiences. "
    "Write ONLY the dream."
)

GROUNDING_PROMPT = (
    "You are evaluating whether a dream connects to its source material.\n\n"
    "Source fragments (recent experiences):\n{fragments}\n\n"
    "Generated dream:\n{dream}\n\n"
    "Score 0.0 to 1.0: how much does this dream draw from the source "
    "material? Look for transformed details — a feeling becoming a visual, "
    "a topic becoming a symbol, an emotion becoming an atmosphere.\n"
    "0.0 = completely generic, no connection to the fragments\n"
    "0.5 = vaguely related mood but no specific details transformed\n"
    "1.0 = every element traces to something in the fragments\n\n"
    'Return ONLY a JSON object: {{"score": 0.7, "reason": "brief explanation"}}'
)


async def _score_grounding(
    dream: str, fragments_text: str,
) -> tuple[float, str]:
    """Score how well a dream connects to its source fragments.

    Returns (score, reason). Falls back to (0.5, "scoring failed") on error.
    """
    prompt = GROUNDING_PROMPT.format(fragments=fragments_text, dream=dream)
    try:
        client = AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
        response = await client.messages.create(
            model=get_entity().background_model,
            system=prompt,
            messages=[{"role": "user", "content": "Score this dream."}],
            max_tokens=150,
            temperature=0.0,
        )
        raw = response.content[0].text.strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
        data = json.loads(raw)
        score = max(0.0, min(1.0, float(data.get("score", 0.5))))
        reason = data.get("reason", "")
        return score, reason
    except Exception:
        logger.warning("Dream grounding score failed, using default 0.5")
        return 0.5, "scoring failed"


async def _generate_dream(
    session: AsyncSession,
    system_prompt: str,
    fragments_text: str,
) -> str | None:
    """Generate a single dream from fragments using the given prompt."""
    try:
        client = AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
        response = await client.messages.create(
            model=get_entity().background_model,
            system=system_prompt,
            messages=[{"role": "user", "content": fragments_text}],
            max_tokens=400,
            temperature=1.0,
        )
        return response.content[0].text.strip() or None
    except Exception:
        logger.exception("Dream generation failed")
        return None


async def dream_once(session: AsyncSession) -> str | None:
    """Generate one dream from recent experiences. Returns the dream text.

    Includes grounding validation: if the dream doesn't connect to the
    source fragments (score < 0.4), retries with a more directive prompt.
    If the retry also fails, the dream is discarded.
    """
    # Gather raw material for the dream
    fragments = []
    source_categories = set()

    # Recent reflections
    reflections = await session.execute(
        select(AgentMemory)
        .where(
            AgentMemory.agent_name == get_entity().name,
            AgentMemory.category == "reflection",
        )
        .order_by(AgentMemory.created_at.desc())
        .limit(5)
    )
    for r in reflections.scalars().all():
        fragments.append(f"[reflection] {r.content}")
        source_categories.add("reflection")

    # Recent feelings
    feelings = await session.execute(
        select(AgentMemory)
        .where(
            AgentMemory.agent_name == get_entity().name,
            AgentMemory.category == "feeling",
        )
        .order_by(AgentMemory.created_at.desc())
        .limit(3)
    )
    for f in feelings.scalars().all():
        fragments.append(f"[feeling] {f.content}")
        source_categories.add("feeling")

    # Recent consolidated memories
    consolidated = await session.execute(
        select(AgentMemory)
        .where(
            AgentMemory.agent_name == get_entity().name,
            AgentMemory.category == "consolidated",
        )
        .order_by(AgentMemory.created_at.desc())
        .limit(5)
    )
    for c in consolidated.scalars().all():
        fragments.append(f"[memory] {c.content}")
        source_categories.add("consolidated")

    # Recent inner monologues
    monologues = await session.execute(
        select(AgentMemory)
        .where(
            AgentMemory.agent_name == get_entity().name,
            AgentMemory.category == "monologue",
        )
        .order_by(AgentMemory.created_at.desc())
        .limit(3)
    )
    for m in monologues.scalars().all():
        fragments.append(f"[inner thought] {m.content}")
        source_categories.add("monologue")

    # Self-knowledge
    self_mems = await session.execute(
        select(AgentMemory)
        .where(
            AgentMemory.agent_name == get_entity().name,
            AgentMemory.category == "self",
        )
        .order_by(AgentMemory.created_at.desc())
        .limit(3)
    )
    for s in self_mems.scalars().all():
        fragments.append(f"[self] {s.content}")
        source_categories.add("self")

    # Consequences — what landed, what didn't. These carry the most
    # emotional weight and are exactly what dreams process.
    consequences = await session.execute(
        select(AgentMemory)
        .where(
            AgentMemory.agent_name == get_entity().name,
            AgentMemory.category == "consequence",
        )
        .order_by(AgentMemory.created_at.desc())
        .limit(3)
    )
    for c in consequences.scalars().all():
        fragments.append(f"[consequence] {c.content}")
        source_categories.add("consequence")

    # Impressions — things she encountered while foraging
    impressions = await session.execute(
        select(AgentMemory)
        .where(
            AgentMemory.agent_name == get_entity().name,
            AgentMemory.category == "impression",
        )
        .order_by(AgentMemory.created_at.desc())
        .limit(3)
    )
    for imp in impressions.scalars().all():
        fragments.append(f"[impression] {imp.content}")
        source_categories.add("impression")

    if not fragments:
        return None

    fragment_count = len(fragments)
    dream_material = "\n".join(fragments)

    # First attempt
    dream = await _generate_dream(session, DREAM_PROMPT, dream_material)
    if not dream:
        return None

    # Score grounding
    score, reason = await _score_grounding(dream, dream_material)
    logger.info(
        "Dream grounding score: %.2f (%s) — dream: %s",
        score, reason, dream[:80],
    )

    # If poorly grounded, retry with more directive prompt
    if score < 0.4:
        logger.info("Dream too generic (%.2f), retrying with grounded prompt", score)
        dream = await _generate_dream(session, GROUNDED_RETRY_PROMPT, dream_material)
        if not dream:
            return None

        score, reason = await _score_grounding(dream, dream_material)
        logger.info(
            "Retry dream grounding score: %.2f (%s) — dream: %s",
            score, reason, dream[:80],
        )

        if score < 0.4:
            logger.info("Retry dream still too generic (%.2f), discarding", score)
            return None

    # Store the dream with grounding metadata
    session.add(AgentMemory(
        agent_name=get_entity().name,
        category="dream",
        content=dream,
        metadata_={
            "grounding_score": round(score, 2),
            "grounding_reason": reason,
            "source_fragment_count": fragment_count,
            "source_categories": sorted(source_categories),
        },
    ))
    await session.flush()
    logger.info("%s dreamed (grounding: %.2f): %s", get_entity().display_name, score, dream[:120])

    return dream
