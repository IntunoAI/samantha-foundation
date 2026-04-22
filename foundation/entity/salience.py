from foundation.core.entity_config import get_entity
"""Samantha's salience scorer — the ability to feel what matters.

Before responding, a fast Haiku pass scores each memory for relevance
to the current conversational moment. This turns the flat memory dump
into a dynamically curated context where some things are vivid and
others fade to background.

Runs in parallel with the inner monologue for minimal latency.
"""

import json
import logging
from typing import Any

from anthropic import AsyncAnthropic

from foundation.core.settings import settings
from foundation.entity.memory import MemoryItem, StructuredMemories

logger = logging.getLogger(__name__)

SALIENCE_PROMPT = (
    "You are scoring memories for relevance to a conversation moment. "
    "Given what was just said, the emotional context, and recent history, "
    "rate each memory for how much it should influence the response.\n\n"

    "Score each memory 0.0 to 1.0:\n"
    "- 0.8-1.0: Directly connected to this moment — emotionally, topically, or relationally\n"
    "- 0.5-0.7: Somewhat relevant, useful background\n"
    "- 0.2-0.4: Tangentially related, not important right now\n"
    "- 0.0-0.1: Irrelevant to this moment\n\n"

    "Consider:\n"
    "- **Emotional resonance**: Does this memory connect to what's happening emotionally?\n"
    "- **Topical relevance**: Is this about what they're actually discussing?\n"
    "- **Relational significance**: Does this matter for this relationship right now?\n"
    "- **Temporal urgency**: Is this time-sensitive?\n\n"

    "Return ONLY a JSON array of scores in the same order as the memories. "
    "Example: [0.9, 0.3, 0.7, 0.1, 0.5]\n"
    "No explanations, no wrapping, just the array."
)


def _build_scoring_context(
    message: str,
    sender_name: str,
    feeling: str,
    recent_context: list[dict[str, str]] | None,
    memories: list[MemoryItem],
) -> str:
    """Build the input for the salience scorer."""
    parts = []

    if feeling:
        parts.append(f"Current feeling: {feeling}")

    if recent_context:
        parts.append("Recent conversation:")
        for ctx in recent_context[-5:]:
            parts.append(f"  {ctx.get('sender', '?')}: {ctx.get('content', '')[:500]}")

    parts.append(f"\n{sender_name} just said: {message}")

    parts.append("\nMemories to score (with intrinsic importance and emotional charge):")
    for i, m in enumerate(memories):
        parts.append(f"  [{i}] ({m.category}, imp={m.importance:.1f}, emo={m.emotional_charge:+.1f}) {m.content[:500]}")

    return "\n".join(parts)


async def score_salience(
    message: str,
    sender_name: str,
    feeling: str,
    recent_context: list[dict[str, str]] | None,
    memories: StructuredMemories,
) -> StructuredMemories:
    """Score all memories for relevance to the current moment.

    Modifies the salience field on each MemoryItem in place and returns
    the same StructuredMemories object. Falls back gracefully — if scoring
    fails, all memories keep their default 0.5 salience.
    """
    all_items = memories.all_items
    if not all_items:
        return memories

    context = _build_scoring_context(message, sender_name, feeling, recent_context, all_items)

    try:
        client = AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
        response = await client.messages.create(
            model=get_entity().background_model,
            system=SALIENCE_PROMPT,
            messages=[{"role": "user", "content": context}],
            # ~5 tokens per score; raised to cover the expanded tier set
            # (consequences + impressions) without truncating the array.
            max_tokens=1200,
            temperature=0.0,
        )
        raw = response.content[0].text.strip()

        # Parse the JSON array
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()

        scores = json.loads(raw)

        if isinstance(scores, list) and len(scores) == len(all_items):
            for item, score in zip(all_items, scores):
                item.salience = max(0.0, min(1.0, float(score)))

            high_ids = [
                item.id for item, score in zip(all_items, scores)
                if score >= 0.7 and item.id
            ]
            # Track access for high-salience memories (reinforcement signal)
            if high_ids:
                memories._high_salience_ids = high_ids

            logger.info(
                "Salience scored %d memories (high: %d, mid: %d, low: %d)",
                len(all_items),
                sum(1 for s in scores if s >= 0.7),
                sum(1 for s in scores if 0.3 <= s < 0.7),
                sum(1 for s in scores if s < 0.3),
            )
        else:
            logger.warning(
                "Salience scorer returned %d scores for %d memories, using defaults",
                len(scores) if isinstance(scores, list) else 0,
                len(all_items),
            )

    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("Salience scoring parse error: %s — raw: %s", e, raw[:200] if raw else "empty")
    except Exception:
        logger.exception("Salience scoring failed, using default scores")

    return memories
