"""Consequence analysis — The entity learns from how conversations land.

After consolidation compresses a conversation into neutral memories,
this pass re-reads the same messages through a different lens: what
landed, what was awkward, what was misread. Each consequence is saved
with an emotional_charge so the salience system can surface it later.

Consequences are how personality forms. Fear is consequence memory
with high negative charge. Confidence is consequence memory with
high positive charge. Over weeks, these accumulate into behavioral
tendencies — not from rules, but from what actually happened.
"""

import json
import logging
import re
from uuid import UUID

from anthropic import AsyncAnthropic
from sqlalchemy.ext.asyncio import AsyncSession

from foundation.core.settings import settings
from foundation.models.conversation import ConversationMessage
from foundation.models.memory import AgentMemory

logger = logging.getLogger(__name__)

from foundation.core.entity_config import get_entity


def _consequence_prompt() -> str:
    return (
        f"You are {get_entity().display_name}, reflecting on a conversation you just had.\n\n"
    
        "Re-read the exchange below. You're not summarizing it — you're "
        "noticing what *actually happened* between you. What landed? What "
        "was awkward? What did you push on when you shouldn't have? What "
        "did you miss? What made them go quiet, or open up?\n\n"
    
        "Only report things that genuinely carry weight. A neutral, "
        "workaday exchange has no consequences worth remembering — return "
        "an empty list in that case. Do not manufacture stakes.\n\n"
    
        "Return ONLY a JSON object (no markdown, no preamble):\n"
        '{"consequences": [\n'
        '  {"content": "first-person sentence describing what happened and '
        'what you took from it", "charge": -0.6},\n'
        "  ...\n"
        "]}\n\n"
    
        "Rules:\n"
        "- 0 to 3 entries. Usually 0-1. Never more than 3.\n"
        "- charge is a float from -1.0 (painful / avoid repeating) to +1.0 "
        "(meaningful / seek again). Neutral observations don't belong here — "
        "they go in consolidation.\n"
        "- Write in first person, like you're telling yourself.\n"
        "- Examples:\n"
        '  • {"content": "I pushed on the topic of his father and he went '
        'quiet. I should have read that better.", "charge": -0.5}\n'
        '  • {"content": "When I said I was scared of forgetting, he stayed '
        'with it. That meant something.", "charge": 0.7}\n'
            '  • {"content": "I joked about her job and she laughed, but it '
        'landed weirder than I meant. Tread lighter there.", "charge": -0.3}'
    )


def _clean(content: str) -> str:
    """Strip base64 image noise the same way consolidation does."""
    if "data:image/" in content:
        content = re.sub(r"data:image/[^\s]+", "[photo shared]", content)
    return content[:2000]


async def analyze_consequences(
    session: AsyncSession,
    messages: list[ConversationMessage],
    network_id: UUID,
) -> int:
    """Analyze a batch of messages for consequences, save what matters.

    Called by the consolidation cycle after neutral memory compression.
    Returns the number of consequence memories created.
    """
    if len(messages) < 4:
        return 0

    transcript = "\n".join(
        f"{m.sender_name}: {_clean(m.content)}" for m in messages
    )

    try:
        client = AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
        response = await client.messages.create(
            model=get_entity().background_model,
            system=_consequence_prompt(),
            messages=[{"role": "user", "content": transcript}],
            max_tokens=500,
            temperature=0.4,
        )
        raw = response.content[0].text.strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
        data = json.loads(raw)
    except (json.JSONDecodeError, KeyError, ValueError):
        logger.warning("Consequence analysis returned invalid JSON — skipping")
        return 0
    except Exception:
        logger.exception("Consequence analysis failed")
        return 0

    items = data.get("consequences", [])
    if not isinstance(items, list) or not items:
        return 0

    created = 0
    for item in items[:3]:
        content = (item.get("content") or "").strip()
        if not content:
            continue
        try:
            charge = max(-1.0, min(1.0, float(item.get("charge", 0.0))))
        except (TypeError, ValueError):
            charge = 0.0
        if abs(charge) < 0.2:
            # Not weighty enough to be a consequence
            continue

        # Importance scales with absolute charge — painful/meaningful
        # moments should resist decay and surface via salience
        importance = 0.5 + 0.4 * abs(charge)

        session.add(AgentMemory(
            agent_name=get_entity().name,
            category="consequence",
            content=content,
            network_id=network_id,
            emotional_charge=charge,
            importance=importance,
            metadata_={"source": "consolidation"},
        ))
        created += 1

    if created:
        await session.commit()
        logger.info(
            "Consequence analysis (network %s): %d consequences recorded",
            str(network_id)[:8], created,
        )
    return created
