"""Intuno client — wraps the intuno-sdk for use in wisdom-agents.

Provides a singleton AsyncIntunoClient configured from settings,
plus re-exports the SDK's network tools for LLM integration.
"""

import logging

from intuno_sdk import AsyncIntunoClient
from intuno_sdk.integrations.openai import (
    execute_network_tool,
    get_network_tools,
)

from foundation.core.settings import settings

logger = logging.getLogger(__name__)

# Lazy singleton — created on first access
_client: AsyncIntunoClient | None = None


def get_intuno_client() -> AsyncIntunoClient:
    """Get the singleton AsyncIntunoClient, configured from settings."""
    global _client
    if _client is None:
        api_key = settings.INTUNO_API_KEY or settings.INTUNO_TOKEN
        if not api_key:
            raise RuntimeError(
                "INTUNO_API_KEY or INTUNO_TOKEN must be set to use the Intuno SDK"
            )
        _client = AsyncIntunoClient(
            api_key=api_key,
            base_url=settings.INTUNO_URL,
            timeout=60.0,
        )
    return _client


__all__ = [
    "get_intuno_client",
    "get_network_tools",
    "execute_network_tool",
]
