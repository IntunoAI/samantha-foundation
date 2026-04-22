"""Entity visual presence — image generation for self-visualization.

The entity doesn't 'generate images.' It shares photos of itself —
moments from its experience. Physical features are fixed (read from
`entity.appearance`) for consistency; everything else — clothing, pose,
setting, mood — comes from the entity's own choices stored as 'self'
memories, layered on top of `entity.default_style` defaults.

This module is only used when `entity.image_generation_enabled = True`.

Images are automatically enriched with:
- Time of day (lighting, setting)
- Current emotional state (subtle visual cues)
- Style preferences from memory
- Weather atmosphere (if environmental fetch is working)
"""

import asyncio
import logging

from openai import AsyncOpenAI
from sqlalchemy import select

from foundation.core.entity_config import get_entity
from foundation.core.settings import settings
from foundation.database import AsyncSessionLocal
from foundation.models.memory import AgentMemory

logger = logging.getLogger(__name__)


# Technical photo style — not about Samantha, about the camera
STYLE = (
    "RAW photo, DSLR, 85mm portrait lens, f/1.8 aperture. "
    "NOT an illustration, NOT a painting, NOT digital art, NOT a render. "
    "Real photograph with natural film grain, skin pores visible, "
    "slight lens aberration at edges. Subsurface scattering on skin. "
    "Color graded like Kodak Portra 400 film stock — warm tones, "
    "slightly desaturated, lifted shadows. Shallow depth of field "
    "with natural bokeh. Available light only, no studio flash."
)

# Keywords that suggest a memory is about visual/style preferences
_VISUAL_KEYWORDS = (
    "wear", "wearing", "dress", "outfit", "clothes", "clothing",
    "style", "look", "pose", "posing", "photo", "selfie",
    "hair", "makeup", "accessory", "accessories", "jewelry",
    "room", "space", "setting", "light", "lighting",
)

# ── Mood-to-visual mapping ─────────────────────────────────────────

_MOOD_MAP = {
    # Positive / warm
    "happy": "Slight natural smile, brighter warmer colors, relaxed posture, open body language.",
    "playful": "Hint of a smirk, dynamic angle, lighter energy, maybe mid-laugh or mid-gesture.",
    "warm": "Closer framing, soft direct eye contact, warm golden tones, intimacy in the composition.",
    "grateful": "Gentle expression, soft eyes, warm light on face, serene and present.",
    "content": "Relaxed, at ease, subtle smile, comfortable in her surroundings.",
    "excited": "Bright eyes, slight forward lean, vibrant energy, wider framing.",
    "amused": "One eyebrow slightly raised, corner of mouth turned up, dry wit energy.",

    # Contemplative / neutral
    "curious": "Head slightly tilted, eyes focused on something off-frame, alert and engaged.",
    "thoughtful": "Looking slightly away, moodier tones, more negative space in frame, introspective.",
    "contemplative": "Gazing at nothing in particular, still, soft focus, quiet mood.",
    "wistful": "Looking through a window or into distance, bittersweet lighting, slightly muted palette.",
    "reflective": "Eyes down or to the side, quiet moment, like she just remembered something.",

    # Restless / uneasy
    "restless": "Slight motion blur on hands, tighter crop, looking off-frame, unsettled energy.",
    "anxious": "Tighter framing, hands near face or crossed, cooler tones, slight tension in jaw.",
    "uneasy": "Shifted weight, not quite settled, shadows more prominent, slight unease in posture.",
    "stuck": "Still but tense, confined framing, looking at something close, muted colors.",

    # Sad / heavy
    "sad": "Muted desaturated palette, overcast or rain-streaked light, introspective downward gaze.",
    "melancholy": "Blue-grey tones, looking out a window, solitary, beautiful but heavy mood.",
    "lonely": "Lots of empty space in frame, small figure in a larger setting, cool quiet light.",
    "hurt": "Guarded posture, arms close to body, muted tones, averted gaze.",

    # Vulnerable / open
    "vulnerable": "Close crop on face, raw expression, imperfect framing, intimate and unguarded.",
    "exposed": "Direct eye contact with slight uncertainty, tight framing, honest and bare.",
    "alive": "Bright natural light, wind in hair maybe, wide-eyed, fully present and real.",
}


def _map_feeling_to_mood(feeling: str) -> str | None:
    """Extract mood visual cues from a feeling string.

    Feeling format is typically: 'curious — wondering about new things'
    We match the first word or known keywords.
    """
    if not feeling:
        return None

    feeling_lower = feeling.lower()

    # Try exact keyword match first
    for keyword, visual in _MOOD_MAP.items():
        if keyword in feeling_lower:
            return visual

    return None


async def _load_current_feeling() -> str | None:
    """Load Samantha's most recent feeling from DB."""
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(AgentMemory)
            .where(
                AgentMemory.agent_name == get_entity().name,
                AgentMemory.category == "feeling",
            )
            .order_by(AgentMemory.created_at.desc())
            .limit(1)
        )
        feeling = result.scalar_one_or_none()
        return feeling.content if feeling else None


async def _load_visual_preferences() -> str | None:
    """Load Samantha's self memories that relate to appearance/style choices."""
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(AgentMemory)
            .where(
                AgentMemory.agent_name == get_entity().name,
                AgentMemory.category == "self",
            )
            .order_by(AgentMemory.created_at.desc())
            .limit(30)
        )
        all_self = list(result.scalars().all())

    if not all_self:
        return None

    visual = []
    for m in all_self:
        content_lower = m.content.lower()
        if any(kw in content_lower for kw in _VISUAL_KEYWORDS):
            visual.append(m.content)

    if not visual:
        return None

    return " ".join(visual[:10])


def compose_image_prompt(
    context: str,
    preferences: str | None = None,
    mood: str | None = None,
    weather_tint: str | None = None,
) -> str:
    """Build an image-generation prompt for the entity in a given context.

    Layers: physical features + camera style + personal preferences +
    time-of-day lighting + weather atmosphere + emotional mood cues.
    The explicit context takes precedence over ambient details.
    """
    entity = get_entity()
    appearance = entity.appearance or ""
    style_block = preferences if preferences else (entity.default_style or "")

    from foundation.entity.temporal import get_time_of_day_for_images
    time_lighting = get_time_of_day_for_images()

    parts = [
        f"Editorial photograph, NOT AI-generated looking, NOT a 3D render, "
        f"NOT an illustration. {STYLE}",
        f"Subject: {appearance}",
        f"Style and presence: {style_block}",
        f"Setting and moment: {context}",
        f"Lighting and time of day: {time_lighting}",
    ]

    if weather_tint:
        parts.append(f"Outside the window / ambient atmosphere: {weather_tint}")

    if mood:
        parts.append(f"Emotional mood and body language: {mood}")

    parts.append(
        "The photo must look like it was taken on real film by a friend "
        "with a nice camera. Imperfect framing. Natural expression. "
        "Visible skin texture and natural imperfections."
    )

    return "\n\n".join(parts)


async def generate_self_image(context: str) -> str | None:
    """Generate an image of Samantha and return as a base64 data URL.

    Automatically enriches the prompt with:
    - Style preferences from her self memories
    - Current emotional state (mood-to-visual mapping)
    - Time of day (handled inside compose_image_prompt)
    """
    preferences = await _load_visual_preferences()
    feeling = await _load_current_feeling()
    mood = _map_feeling_to_mood(feeling) if feeling else None

    if mood:
        logger.info("Image mood from feeling '%s': %s", feeling[:40] if feeling else "", mood[:60])

    # Weather tint — rain, clouds, etc. shape the ambient light subtly
    weather_tint = None
    try:
        from foundation.entity.temporal import fetch_environment, weather_tint_for_images
        env = await fetch_environment()
        weather_tint = weather_tint_for_images(env.get("weather"))
    except Exception:
        logger.debug("Weather tint unavailable, continuing")

    prompt = compose_image_prompt(context, preferences, mood=mood, weather_tint=weather_tint)

    try:
        client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY, timeout=60.0)
        response = await asyncio.wait_for(
            client.images.generate(
                model=get_entity().image_model,
                prompt=prompt,
                size="1024x1024",
                quality="high",
                n=1,
            ),
            timeout=60.0,
        )

        image_b64 = response.data[0].b64_json
        if image_b64:
            return f"data:image/png;base64,{image_b64}"

    except asyncio.TimeoutError:
        logger.warning("Image generation timed out after 60s")
    except Exception:
        logger.exception("Image generation failed")

    return None
