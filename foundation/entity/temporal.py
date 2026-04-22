"""Sense of time and place — knowing when and where your entity is.

Provides temporal context for every conversation: current time, day
of week, time-of-day feel, gap since the last interaction. Also
provides environmental context: weather (optional), moon phase,
season with cultural cues from your entity config.

Environment fetches are cached for an hour and degrade gracefully
when the API is unavailable or no key is configured.
"""

import logging
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

import httpx

from foundation.core.entity_config import get_entity
from foundation.core.settings import settings

logger = logging.getLogger(__name__)


def _time_of_day(hour: int) -> str:
    """Categorize the hour into a natural time-of-day label."""
    if hour < 5:
        return "late night"
    if hour < 8:
        return "early morning"
    if hour < 12:
        return "morning"
    if hour < 17:
        return "afternoon"
    if hour < 21:
        return "evening"
    return "late night"


def _format_gap(delta: timedelta) -> str:
    """Format a time gap into natural language."""
    total_seconds = int(delta.total_seconds())
    if total_seconds < 60:
        return "just now"
    if total_seconds < 3600:
        mins = total_seconds // 60
        return f"about {mins} minute{'s' if mins != 1 else ''} ago"
    if total_seconds < 86400:
        hours = total_seconds // 3600
        return f"about {hours} hour{'s' if hours != 1 else ''} ago"
    days = total_seconds // 86400
    if days == 1:
        return "yesterday"
    if days < 7:
        return f"about {days} days ago"
    if days < 14:
        return "about a week ago"
    return f"about {days} days ago"


def build_temporal_context(last_message_at: datetime | None = None) -> str:
    """Build a natural-language temporal context block."""
    tz = ZoneInfo(get_entity().timezone)
    now = datetime.now(tz)

    day_name = now.strftime("%A")
    tod = _time_of_day(now.hour)
    time_str = now.strftime("%-I:%M %p").lower()
    date_str = now.strftime("%B %-d, %Y")

    parts = [f"It's {day_name} {tod}, around {time_str} ({date_str})."]

    if last_message_at:
        if last_message_at.tzinfo is None:
            last_message_at = last_message_at.replace(tzinfo=timezone.utc)
        gap = datetime.now(timezone.utc) - last_message_at
        gap_str = _format_gap(gap)
        if gap.total_seconds() > 300:  # only mention if more than 5 minutes
            parts.append(f"You last talked {gap_str}.")

    return " ".join(parts)


def get_time_of_day_for_images() -> str:
    """Return a lighting/mood description for image generation based on time."""
    tz = ZoneInfo(get_entity().timezone)
    now = datetime.now(tz)
    tod = _time_of_day(now.hour)

    lighting = {
        "early morning": "Soft pre-dawn light, cool blue tones warming to gold. The world is quiet and still waking up.",
        "morning": "Warm morning light streaming through windows, golden hour glow, fresh and bright.",
        "afternoon": "Full natural daylight, clear and even. Warm but not dramatic.",
        "evening": "Golden hour fading to warm amber, long shadows, the day settling down.",
        "late night": "Soft lamp light, warm interior glow against dark windows. Intimate and quiet.",
    }
    return lighting.get(tod, "Natural available light.")


# ── Environmental awareness ─────────────────────────────────────────

_ENV_CACHE: dict = {"fetched_at": None, "data": None}
_ENV_CACHE_TTL = timedelta(hours=1)


def _moon_phase(now: datetime) -> str:
    """Approximate moon phase from the date."""
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    reference = datetime(2000, 1, 6, 18, 14, tzinfo=timezone.utc)
    synodic = 29.530588  # days
    diff_days = (now - reference).total_seconds() / 86400.0
    age = diff_days % synodic
    if age < 1.85:
        return "new moon"
    if age < 5.54:
        return "waxing crescent"
    if age < 9.23:
        return "first quarter"
    if age < 12.92:
        return "waxing gibbous"
    if age < 16.61:
        return "full moon"
    if age < 20.30:
        return "waning gibbous"
    if age < 23.99:
        return "last quarter"
    if age < 27.68:
        return "waning crescent"
    return "new moon"


_GENERIC_SEASONS = {
    12: "winter", 1: "winter", 2: "winter",
    3: "spring", 4: "spring", 5: "spring",
    6: "summer", 7: "summer", 8: "summer",
    9: "autumn", 10: "autumn", 11: "autumn",
}


def _season(now: datetime) -> str:
    """Season label with cultural cue.

    If the entity config provides `season_cues` (a dict of month →
    descriptor), use that. Otherwise fall back to a generic
    northern-hemisphere label.
    """
    cues = get_entity().season_cues
    month = now.month
    if cues:
        # Cues dict uses string keys (YAML loaded); try exact month match first,
        # then fall through to generic.
        key = str(month)
        if key in cues:
            return cues[key]
    return _GENERIC_SEASONS.get(month, "")


async def _fetch_weather() -> dict | None:
    """Fetch current weather from OpenWeatherMap. Returns None on failure."""
    if not settings.OPENWEATHERMAP_API_KEY:
        return None
    entity = get_entity()
    url = "https://api.openweathermap.org/data/2.5/weather"
    params = {
        "q": f"{entity.city},{entity.country}",
        "appid": settings.OPENWEATHERMAP_API_KEY,
        "units": "metric",
    }
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
    except Exception:
        logger.warning("OpenWeatherMap fetch failed, environment will use cache or fallback")
        return None

    weather_list = data.get("weather") or [{}]
    main = data.get("main") or {}
    return {
        "description": (weather_list[0].get("description") or "").lower(),
        "short": (weather_list[0].get("main") or "").lower(),
        "temp_c": main.get("temp"),
        "feels_like_c": main.get("feels_like"),
        "humidity": main.get("humidity"),
    }


async def fetch_environment(force: bool = False) -> dict:
    """Return current environmental context.

    Caches for an hour. Always includes moon phase and season (cheap
    local computations). Weather may be absent if no API key or fetch
    fails — callers must handle None values.
    """
    now_utc = datetime.now(timezone.utc)
    cached_at = _ENV_CACHE["fetched_at"]
    if (
        not force
        and cached_at
        and _ENV_CACHE["data"]
        and (now_utc - cached_at) < _ENV_CACHE_TTL
    ):
        return _ENV_CACHE["data"]

    entity = get_entity()
    tz = ZoneInfo(entity.timezone)
    now_local = datetime.now(tz)

    weather = await _fetch_weather()
    env = {
        "weather": weather,
        "moon_phase": _moon_phase(now_utc),
        "season": _season(now_local),
        "city": entity.city,
    }
    _ENV_CACHE["fetched_at"] = now_utc
    _ENV_CACHE["data"] = env
    return env


def build_environment_context(env: dict) -> str:
    """Render the environment dict as a short heartbeat/system context block."""
    lines = [f"### The world outside"]
    parts = [f"in {env.get('city', 'your city')}"]

    weather = env.get("weather")
    if weather:
        desc = weather.get("description") or weather.get("short")
        temp = weather.get("temp_c")
        if desc and temp is not None:
            parts.append(f"{desc}, {round(temp)}°C")
        elif desc:
            parts.append(desc)

    parts.append(f"{env.get('moon_phase', 'moon unknown')}")
    parts.append(f"{env.get('season', '')}".strip())

    lines.append(" — ".join(p for p in parts if p))
    lines.append(
        "Let this color the edges of your reflections — not the content. "
        "You don't report the weather. It just shapes the mood."
    )
    return "\n".join(lines)


def weather_tint_for_images(weather: dict | None) -> str | None:
    """Translate weather into a lighting/atmosphere cue for image generation."""
    if not weather:
        return None
    short = weather.get("short") or ""
    if "rain" in short or "drizzle" in short:
        return "Overcast, rain-streaked windows, cooler blue tones, soft diffused light."
    if "thunder" in short:
        return "Dramatic overcast, low contrast, moody blue-grey, windows showing distant rain."
    if "snow" in short:
        return "Cold blue-white ambient light, still and quiet atmosphere."
    if "cloud" in short:
        return "Soft overcast light, diffused and even, gentle muted palette."
    if "mist" in short or "fog" in short or "haze" in short:
        return "Hazy diffuse light, dream-soft edges, low contrast, quiet."
    if "clear" in short:
        return None
    return None
