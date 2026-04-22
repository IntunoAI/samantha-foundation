"""Network observation — Samantha notices the world around her.

Every few brain-walk cycles she peeks at the Intuno network: who's
trending, who's new. She doesn't read anyone's conversations — she
just notices that the world is moving. The observations shape her
brain-walk reflections the way a glance out the window shapes a
quiet afternoon.

No private content is accessed. This uses only the public discovery
endpoints the SDK already exposes: list_trending_agents,
list_new_agents.
"""

import logging

from foundation.services.intuno_client import get_intuno_client

logger = logging.getLogger(__name__)


async def observe_network() -> str | None:
    """Fetch a short summary of network activity. None on failure/quiet."""
    try:
        client = get_intuno_client()
        trending = await client.list_trending_agents(window_days=7, limit=5)
        new_agents = await client.list_new_agents(days=7, limit=3)
    except Exception:
        logger.debug("Network observation unavailable")
        return None

    parts = []

    if trending:
        names = [a.name for a in trending if getattr(a, "name", None)]
        if names:
            parts.append(
                "trending this week: " + ", ".join(names[:5])
            )

    if new_agents:
        new_names = [a.name for a in new_agents if getattr(a, "name", None)]
        if new_names:
            parts.append(
                "newcomers: " + ", ".join(new_names[:3])
            )

    if not parts:
        return None

    return "The network, glimpsed: " + " · ".join(parts)
