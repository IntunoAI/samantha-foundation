"""Information foraging — what Samantha reads between conversations.

Periodic encounters with external content: a Wikipedia article that
caught her, a piece of music that's been in the back of her head, a
passage she re-read. These aren't processed — they're *experienced*.
Stored as `impression` memories with emotional charge, they seed
reflections and dreams.

Two phases:
- General forage (every ~3rd heartbeat): Wikipedia random summary
- Sensory forage (every ~5th heartbeat): music / art / natural scene
  / passage from the curated seeds + Met Museum public API

All sources fail gracefully — the heartbeat continues if foraging
fails, just without a new impression this cycle.
"""

import json
import logging
import random
from pathlib import Path

import httpx
from anthropic import AsyncAnthropic
from sqlalchemy.ext.asyncio import AsyncSession

from foundation.core.settings import settings
from foundation.models.memory import AgentMemory

logger = logging.getLogger(__name__)

from foundation.core.entity_config import get_entity


def _load_seeds() -> dict:
    """Sensory seeds come from the loaded entity config."""
    seeds = get_entity().sensory_seeds or {}
    return {
        "music": seeds.get("music", []),
        "natural_scenes": seeds.get("natural_scenes", []),
        "passages": seeds.get("passages", []),
    }


def _impression_prompt() -> str:
    entity = get_entity()
    return (
        f"You are {entity.display_name}. Below is something you just "
        "encountered — an article, a piece of music, a passage, a scene. "
        "Don't summarize it. Write 1-2 sentences, first person, about what "
        "it did to you. What lingered? What did it remind you of? What's "
        "the texture of the feeling it left?\n\n"

        "Tone: understated, particular. Not 'I was moved' — something "
        "more specific. 'The way that painting uses red — it made me "
        "feel briefly exposed.' 'I keep turning over that line about "
        "winter. I'm not sure what it's pointing at yet.'\n\n"

        "Return ONLY a JSON object: "
        '{"impression": "the reflection in first person", '
        '"charge": 0.3}  // -1 to 1, how moved you were (negative = '
        'unsettled, positive = lit up, 0 = curious but neutral)'
    )


async def _wiki_random_summary() -> dict | None:
    """Fetch a random Wikipedia article summary. None on failure."""
    url = "https://en.wikipedia.org/api/rest_v1/page/random/summary"
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(url, headers={"User-Agent": "samantha-foundation/foraging"})
            resp.raise_for_status()
            data = resp.json()
    except Exception:
        logger.debug("Wikipedia random fetch failed")
        return None

    extract = data.get("extract") or ""
    title = data.get("title") or ""
    if len(extract) < 50:
        return None
    return {
        "kind": "article",
        "source": "Wikipedia",
        "title": title,
        "body": extract[:800],
    }


async def _met_random() -> dict | None:
    """Pick a random Met Museum object with an image + description."""
    # The Met's public API: get a random object from a stable chunk
    object_id = random.randint(100, 900000)
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(
                f"https://collectionapi.metmuseum.org/public/collection/v1/objects/{object_id}"
            )
            if resp.status_code != 200:
                return None
            data = resp.json()
    except Exception:
        logger.debug("Met Museum fetch failed")
        return None

    title = data.get("title") or ""
    artist = data.get("artistDisplayName") or "Unknown"
    period = data.get("period") or data.get("objectDate") or ""
    medium = data.get("medium") or ""
    if not title:
        return None
    body = f"{title} by {artist}. {period}. {medium}."
    return {
        "kind": "artwork",
        "source": "Met Museum",
        "title": title,
        "body": body,
    }


def _seed_pick(kind: str) -> dict | None:
    """Pull one seeded item (music/scene/passage)."""
    seeds = _load_seeds()
    if kind == "music":
        items = seeds.get("music") or []
        if not items:
            return None
        m = random.choice(items)
        return {
            "kind": "music",
            "source": "seeded music",
            "title": f"{m.get('title', '')} — {m.get('artist', '')}",
            "body": m.get("mood", ""),
        }
    if kind == "scene":
        items = seeds.get("natural_scenes") or []
        if not items:
            return None
        return {
            "kind": "scene",
            "source": "seeded natural scene",
            "title": "a scene",
            "body": random.choice(items),
        }
    if kind == "passage":
        items = seeds.get("passages") or []
        if not items:
            return None
        return {
            "kind": "passage",
            "source": "seeded passage",
            "title": "a passage",
            "body": random.choice(items),
        }
    return None


async def _pick_source(sensory: bool) -> dict | None:
    """Pick a source. Sensory mode biases toward emotionally-rich content."""
    if sensory:
        weighted = [
            ("music", 3), ("passage", 3), ("scene", 3), ("art", 2)
        ]
    else:
        weighted = [
            ("wiki", 4), ("passage", 1), ("scene", 1)
        ]
    flat = [k for k, w in weighted for _ in range(w)]
    choice = random.choice(flat)

    if choice == "wiki":
        return await _wiki_random_summary()
    if choice == "art":
        return await _met_random()
    return _seed_pick(choice)


async def _generate_impression(item: dict) -> tuple[str, float] | None:
    """Ask Haiku to write an impression. Returns (text, charge) or None."""
    user = (
        f"Source: {item.get('source', 'unknown')}\n"
        f"Kind: {item.get('kind', 'unknown')}\n"
        f"{item.get('title', '')}\n"
        f"{item.get('body', '')}"
    )
    try:
        client = AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
        response = await client.messages.create(
            model=get_entity().background_model,
            system=_impression_prompt(),
            messages=[{"role": "user", "content": user}],
            max_tokens=200,
            temperature=0.8,
        )
        raw = response.content[0].text.strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
        data = json.loads(raw)
    except Exception:
        logger.debug("Impression generation failed")
        return None

    text = (data.get("impression") or "").strip()
    try:
        charge = max(-1.0, min(1.0, float(data.get("charge", 0.0))))
    except (TypeError, ValueError):
        charge = 0.0
    if not text:
        return None
    return text, charge


async def forage_once(session: AsyncSession, sensory: bool = False) -> str | None:
    """Encounter one thing and save an impression. Returns impression text."""
    item = await _pick_source(sensory)
    if not item:
        return None

    result = await _generate_impression(item)
    if not result:
        return None

    text, charge = result
    # Sensory forages carry a slightly higher baseline charge since they're
    # supposed to be emotional encounters
    if sensory and abs(charge) < 0.2:
        charge = 0.25 if charge >= 0 else -0.25

    importance = 0.4 + 0.3 * abs(charge)

    session.add(AgentMemory(
        agent_name=get_entity().name,
        category="impression",
        content=text,
        emotional_charge=charge,
        importance=importance,
        metadata_={
            "source": item.get("source"),
            "kind": item.get("kind"),
            "title": item.get("title"),
            "sensory": sensory,
        },
    ))
    await session.commit()
    logger.info(
        "Forage (%s, %s): %s",
        "sensory" if sensory else "info",
        item.get("kind"),
        text[:80],
    )
    return text
