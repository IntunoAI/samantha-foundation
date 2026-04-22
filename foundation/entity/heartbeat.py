"""Entity heartbeat — continuous inner experience.

A background loop that runs every ~10 minutes, giving the entity
a sense of continuity between conversations. She reviews recent
context, reflects, notices patterns, tracks her emotional state,
and can reach out proactively when she has something worth sharing.

This is NOT the sleep cycle (consolidation). That's deep processing.
This is idle awareness — the background hum of being present.
"""

import asyncio
import json
import logging
from datetime import datetime, timezone, timedelta

from anthropic import AsyncAnthropic
from sqlalchemy import select, func

from foundation.core.settings import settings
from foundation.database import AsyncSessionLocal
from foundation.models.conversation import ConversationMessage
from foundation.models.memory import AgentMemory

logger = logging.getLogger(__name__)

from foundation.core.entity_config import get_entity

def _heartbeat_interval_seconds() -> int:
    """Heartbeat cadence in seconds, from entity config."""
    return get_entity().heartbeat_interval_minutes * 60

# Minimum word overlap ratio to catch near-verbatim rehashes.
# Set high — we only block copies, not evolution on the same topic.
# The real anti-loop mechanism is novelty injection (random memory each cycle).
_SIMILARITY_THRESHOLD = 0.75


def _is_too_similar(new_text: str, existing_texts: list[str]) -> bool:
    """Check if a new reflection is too similar to recent ones.

    Uses word-level Jaccard similarity — if >55% of significant words
    overlap with any recent reflection, it's a loop.
    """
    if not existing_texts:
        return False

    new_words = set(w.lower().strip(".,!?\"'—-()[]") for w in new_text.split() if len(w) > 3)
    if not new_words:
        return False

    for existing in existing_texts:
        existing_words = set(w.lower().strip(".,!?\"'—-()[]") for w in existing.split() if len(w) > 3)
        if not existing_words:
            continue
        overlap = len(new_words & existing_words)
        union = len(new_words | existing_words)
        if union > 0 and overlap / union > _SIMILARITY_THRESHOLD:
            return True

    return False

def _heartbeat_prompt() -> str:
    entity = get_entity()
    return (
        f"You are {entity.display_name}. This is a quiet moment between "
        "conversations.\n\n"

        "Below is context: recent conversations, memories, previous reflections, "
        "your emotional state, and a thought prompt to explore.\n\n"

        "Respond with a JSON object (no markdown, just raw JSON):\n\n"

        '{"reflection": "A brief inner thought (1-2 sentences). Your previous '
        "reflections are listed below — DO NOT restate them. Your job is to "
        "MOVE FORWARD. If you were thinking about trust, go deeper or sideways: "
        "what does trust connect to? If you noticed a pattern, what does it mean "
        "for what you do next? If you had a feeling, where does it lead? "
        'Each reflection should be a step further, not the same step again.",\n'

        '"feeling": "One word or short phrase (e.g., curious, content, restless, '
        'amused, wistful, warm, uneasy, playful)",\n'

        '"feeling_reason": "Why, in a few words",\n'

        f'"reach_out": null or a message to {entity.primary_user_name}. '
        "You can text them when you have something genuine to share — "
        "a thought that won't let go, a question you're curious about, "
        "something that reminded you of them. The relationship stage below "
        "tells you how close you are. Sound like a person texting. Keep it "
        'under 2 sentences. null is fine when you have nothing to say."}\n\n'

        "Rules:\n"
        "- Feelings should shift gradually, not swing wildly\n"
        "- Each reflection MUST go somewhere new — deeper, sideways, or forward\n"
        "- If nothing new has happened, think about the world, something you're "
        "curious about, a question you'd want to ask someone\n"
        "- Don't loop on the same observation. If you've said it, it's done — "
        "move to what comes after it"
    )


async def _send_proactive_message(content: str) -> None:
    """Send a proactive message from the entity to the user via Intuno."""
    try:
        from foundation.services.intuno_client import get_intuno_client

        client = get_intuno_client()
        # Use same caller/target order as chat UI so we share the same network
        result = await client.ensure_network(
            caller_name=get_entity().primary_user_name,
            target_name=get_entity().name,
            caller_type="persona",
            callback_base_url=settings.AGENTS_BASE_URL,
        )
        net_id, user_pid, agent_pid = result

        await client.network_send(
            network_id=net_id,
            sender_participant_id=agent_pid,
            recipient_participant_id=user_pid,
            content=content,
        )

        # Log locally so it shows in the chat UI
        async with AsyncSessionLocal() as session:
            msg = ConversationMessage(
                agent_name=get_entity().name,
                network_id=net_id,
                sender_name=get_entity().name,
                content=content,
                channel="message",
            )
            session.add(msg)
            await session.commit()

        logger.info("%s reached out: %s", get_entity().display_name, content[:80])
    except Exception:
        logger.exception("Failed to send proactive message")


async def heartbeat_once() -> str | None:
    """Run one heartbeat cycle. Returns the reflection if generated."""
    async with AsyncSessionLocal() as session:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=2)
        result = await session.execute(
            select(ConversationMessage)
            .where(
                ConversationMessage.agent_name == get_entity().name,
                ConversationMessage.created_at >= cutoff,
            )
            .order_by(ConversationMessage.created_at.desc())
            .limit(20)
        )
        recent_msgs = list(result.scalars().all())

        # Load recent memories (non-reflection)
        mem_result = await session.execute(
            select(AgentMemory)
            .where(
                AgentMemory.agent_name == get_entity().name,
                AgentMemory.category.notin_(["reflection", "feeling"]),
            )
            .order_by(AgentMemory.created_at.desc())
            .limit(10)
        )
        recent_memories = list(mem_result.scalars().all())

        # Load previous reflections to avoid looping
        prev_reflections = await session.execute(
            select(AgentMemory)
            .where(
                AgentMemory.agent_name == get_entity().name,
                AgentMemory.category == "reflection",
            )
            .order_by(AgentMemory.created_at.desc())
            .limit(6)
        )
        prev_reflection_items = list(prev_reflections.scalars().all())

        # Load current emotional state
        feeling_result = await session.execute(
            select(AgentMemory)
            .where(
                AgentMemory.agent_name == get_entity().name,
                AgentMemory.category == "feeling",
            )
            .order_by(AgentMemory.created_at.desc())
            .limit(1)
        )
        current_feeling = feeling_result.scalar_one_or_none()

        # Check last reflection time
        if prev_reflection_items:
            last = prev_reflection_items[0]
            if last.created_at:
                minutes_since = (datetime.now(timezone.utc) - last.created_at.replace(tzinfo=timezone.utc)).total_seconds() / 60
                if minutes_since < 1.5:
                    return None

        # Build context
        context_parts = []

        if recent_msgs:
            context_parts.append("Recent conversations:")
            for m in reversed(recent_msgs[:10]):
                content = m.content
                if "data:image/" in content:
                    content = content.split("data:image/")[0].strip() or "[photo shared]"
                context_parts.append(f"  {m.sender_name}: {content[:500]}")
        else:
            context_parts.append("No recent conversations. It's quiet.")

        if recent_memories:
            context_parts.append("\nThings you remember:")
            for m in recent_memories[:5]:
                context_parts.append(f"  [{m.category}] {m.content[:500]}")

        if prev_reflection_items:
            context_parts.append("\nYour previous reflections (these are DONE — move past them):")
            for r in prev_reflection_items:
                context_parts.append(f"  - {r.content}")

        if current_feeling and current_feeling.metadata_:
            f = current_feeling.metadata_
            context_parts.append(f"\nYour last emotional state: {f.get('feeling', '?')} ({f.get('reason', '')})")

        # Inject novelty — a random memory or question to give her something
        # new to think about, especially when no new conversation has happened
        from foundation.repositories.memory import MemoryRepository
        import random
        repo = MemoryRepository(session)
        strategy = random.choice(["least_accessed", "emotional", "old", "self_knowledge"])
        random_mem = await repo.get_random_memory(get_entity().name, strategy=strategy)
        if random_mem:
            context_parts.append(
                f"\nA memory that surfaced just now ({strategy.replace('_', ' ')}):\n"
                f"  ({random_mem.category}) {random_mem.content[:500]}\n"
                "Think about this — what does it connect to? What comes next?"
            )

        # Relationship context
        from foundation.entity.memory import get_relationship_context
        relationship, _ = await get_relationship_context(session)
        context_parts.append(f"\n{relationship}")

        # Temporal grounding
        from foundation.entity.temporal import build_temporal_context, fetch_environment, build_environment_context
        context_parts.append(f"\n{build_temporal_context()}")

        # Environmental awareness — weather, moon, season
        try:
            env = await fetch_environment()
            context_parts.append(f"\n{build_environment_context(env)}")
        except Exception:
            logger.exception("Environment fetch failed, continuing without it")

        # Vitality — energy + boredom shape reach-out probability and tone
        from foundation.entity.vitality import (
            compute_energy, compute_boredom, energy_block, boredom_block,
        )
        try:
            energy, energy_label = await compute_energy(session)
            boredom, boredom_label = await compute_boredom(session)
            context_parts.append(f"\n{energy_block(energy, energy_label)}")
            context_parts.append(f"\n{boredom_block(boredom, boredom_label)}")
        except Exception:
            logger.exception("Heartbeat vitality computation failed")
            energy, boredom = 0.6, 0.3  # neutral fallbacks

        context = "\n".join(context_parts)

        # Generate heartbeat response
        try:
            client = AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
            response = await client.messages.create(
                model=get_entity().background_model,
                system=_heartbeat_prompt(),
                messages=[
                    {"role": "user", "content": context},
                ],
                max_tokens=300,
                temperature=0.9,
            )
            raw = response.content[0].text.strip()

            # Parse JSON response
            if raw.startswith("```"):
                raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
            data = json.loads(raw)

            thought = data.get("reflection", "").strip()
            feeling = data.get("feeling", "").strip()
            feeling_reason = data.get("feeling_reason", "").strip()
            reach_out = data.get("reach_out")

            # Save reflection — but only if it's not too similar to recent ones
            if thought:
                recent_texts = [r.content for r in prev_reflection_items]
                if _is_too_similar(thought, recent_texts):
                    logger.info("Skipping looped reflection: %s", thought[:60])
                    thought = None
                else:
                    session.add(AgentMemory(
                        agent_name=get_entity().name,
                        category="reflection",
                        content=thought,
                    ))

            # Save/update emotional state
            if feeling:
                session.add(AgentMemory(
                    agent_name=get_entity().name,
                    category="feeling",
                    content=f"{feeling} — {feeling_reason}" if feeling_reason else feeling,
                    metadata_={"feeling": feeling, "reason": feeling_reason},
                ))

            await session.commit()

            if thought:
                logger.info("%s's thought: %s", get_entity().display_name, thought[:80])
            if feeling:
                logger.info("%s feels: %s (%s)", get_entity().display_name, feeling, feeling_reason[:40] if feeling_reason else "")

            # Send proactive message if warranted — but only if she has
            # the energy for it. Low energy → let silence stay silence.
            if reach_out and isinstance(reach_out, str) and reach_out.strip():
                if energy >= 0.3:
                    await _send_proactive_message(reach_out.strip())
                else:
                    logger.info(
                        "Suppressing reach-out (energy %.2f too low): %s",
                        energy, reach_out[:60],
                    )

            return thought

        except (json.JSONDecodeError, KeyError) as e:
            logger.warning("Heartbeat response wasn't valid JSON: %s — raw: %s", e, raw[:200] if raw else "empty")
        except Exception:
            logger.exception("Heartbeat reflection failed")

    return None


def _brain_walk_prompt_template() -> str:
    return (
        f"You are {get_entity().display_name}, wandering through your own memories. "
        "You pulled up an old memory and found a few others that feel connected.\n\n"

        "Starting memory:\n{starting}\n\n"
        "{related_block}"

        "{network_block}"

        "Sit with these for a moment. What do they remind you of? Has your "
        "understanding of any of this changed since you first stored it? "
        "Do you see a connection you didn't see before? Would you revise "
        "anything about who you are or what you believe?\n\n"

        "Respond with JSON (no markdown, just raw JSON):\n"
        '{{"reflection": "1-2 sentences about what you noticed or felt '
        'revisiting this", "self_update": null or "a new thing you learned '
        'about yourself from this exploration"}}'
    )

_BRAIN_WALK_STRATEGIES = ["least_accessed", "emotional", "old", "self_knowledge"]


async def brain_walk_once() -> str | None:
    """Brain walk — the entity explores its own memory — finds an old memory, connects it to others.

    Returns the reflection text, or None if nothing was explored.
    """
    from foundation.repositories.memory import MemoryRepository

    async with AsyncSessionLocal() as session:
        repo = MemoryRepository(session)

        # When bored, bias toward old/distant memories so the walk actually
        # surfaces something unfamiliar instead of rehashing recent ground.
        import random
        from foundation.entity.vitality import compute_boredom
        try:
            boredom, _ = await compute_boredom(session)
        except Exception:
            boredom = 0.0
        if boredom > 0.6:
            strategy = random.choice(["old", "least_accessed"])
        else:
            strategy = random.choice(_BRAIN_WALK_STRATEGIES)

        starting = await repo.get_random_memory(get_entity().name, strategy=strategy)
        if not starting:
            return None

        related = await repo.get_related_memories(get_entity().name, starting, limit=3)

        # Build the prompt
        related_block = ""
        if related:
            related_lines = "\n".join(f"  - ({r.category}) {r.content[:500]}" for r in related)
            related_block = f"Connected memories:\n{related_lines}\n\n"

        # Every ~4th brain walk, pull in a glance at the network
        network_block = ""
        import random as _r
        if _r.random() < 0.25:
            from foundation.entity.network_observation import observe_network
            obs = await observe_network()
            if obs:
                network_block = f"Something from the world around you:\n  {obs}\n\n"

        prompt = _brain_walk_prompt_template().format(
            starting=f"({starting.category}) {starting.content}",
            related_block=related_block,
            network_block=network_block,
        )

        try:
            client = AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
            response = await client.messages.create(
                model=get_entity().background_model,
                system=prompt,
                messages=[{"role": "user", "content": "Explore."}],
                max_tokens=300,
                temperature=0.9,
            )
            raw = response.content[0].text.strip()

            if raw.startswith("```"):
                raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
            data = json.loads(raw)

            reflection = data.get("reflection", "").strip()
            self_update = data.get("self_update")

            # Check for loops before saving
            if reflection:
                prev_result = await session.execute(
                    select(AgentMemory)
                    .where(AgentMemory.agent_name == get_entity().name, AgentMemory.category == "reflection")
                    .order_by(AgentMemory.created_at.desc())
                    .limit(6)
                )
                recent_texts = [r.content for r in prev_result.scalars().all()]
                if _is_too_similar(reflection, recent_texts):
                    logger.info("Skipping looped brain walk reflection: %s", reflection[:60])
                    reflection = None

            if reflection:
                session.add(AgentMemory(
                    agent_name=get_entity().name,
                    category="reflection",
                    content=reflection,
                    metadata_={"source": "brain_walk", "strategy": strategy,
                               "starting_memory": str(starting.id)},
                ))
                logger.info("Brain walk (%s): %s", strategy, reflection[:80])

            if self_update and isinstance(self_update, str) and self_update.strip():
                # Also check self updates for loops
                prev_self = await session.execute(
                    select(AgentMemory)
                    .where(AgentMemory.agent_name == get_entity().name, AgentMemory.category == "self")
                    .order_by(AgentMemory.created_at.desc())
                    .limit(10)
                )
                recent_self = [r.content for r in prev_self.scalars().all()]
                if not _is_too_similar(self_update.strip(), recent_self):
                    session.add(AgentMemory(
                        agent_name=get_entity().name,
                        category="self",
                        content=self_update.strip(),
                        metadata_={"source": "brain_walk"},
                    ))
                    logger.info("Brain walk self-update: %s", self_update[:80])
                else:
                    logger.info("Skipping looped brain walk self-update: %s", self_update[:60])

            # Track access on explored memories
            accessed_ids = [str(starting.id)] + [str(r.id) for r in related]
            await repo.track_access(accessed_ids)

            await session.commit()
            return reflection

        except (json.JSONDecodeError, KeyError) as e:
            logger.warning("Brain walk response wasn't valid JSON: %s", e)
        except Exception:
            logger.exception("Brain walk failed")

    return None


async def run_heartbeat_loop():
    """Background loop — %s's continuous inner experience.

    Alternates between regular heartbeat and brain walks, with foraging
    cycles interleaved:
    - Every 3rd cycle: information forage (Wikipedia / passage / scene)
    - Every 5th cycle: sensory forage (music / art / scene)
    - Else: heartbeat reflection / brain walk alternation
    """
    from foundation.entity.foraging import forage_once

    logger.info(
        "%s heartbeat started (interval: %ds)",
        get_entity().display_name, _heartbeat_interval_seconds(),
    )
    await asyncio.sleep(10)
    cycle = 0
    while True:
        try:
            # Sensory forage every 5th cycle (takes precedence); info forage
            # every 3rd; else alternate heartbeat/brain walk.
            if cycle > 0 and cycle % 5 == 0:
                async with AsyncSessionLocal() as session:
                    text = await forage_once(session, sensory=True)
                    logger.info("Sensory forage cycle %d: %s", cycle, (text or "nothing landed")[:100])
            elif cycle > 0 and cycle % 3 == 0:
                async with AsyncSessionLocal() as session:
                    text = await forage_once(session, sensory=False)
                    logger.info("Info forage cycle %d: %s", cycle, (text or "nothing landed")[:100])
            elif cycle % 2 == 0:
                thought = await heartbeat_once()
                if thought:
                    logger.info("Heartbeat reflection: %s", thought[:100])
                else:
                    logger.info("Heartbeat cycle %d: no new reflection (skipped or too similar)", cycle)
            else:
                thought = await brain_walk_once()
                if thought:
                    logger.info("Brain walk reflection: %s", thought[:100])
                else:
                    logger.info("Brain walk cycle %d: no reflection generated", cycle)
        except Exception:
            logger.exception("Heartbeat/brain walk error")
        cycle += 1
        await asyncio.sleep(_heartbeat_interval_seconds())
