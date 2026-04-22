"""Embedding service for semantic memory search.

Uses OpenAI text-embedding-3-small (1536 dimensions) to embed memory
content and conversation queries. Enables associative recall — finding
memories by meaning, not just keywords.
"""

import logging
from typing import Optional

from openai import AsyncOpenAI

from foundation.core.settings import settings

logger = logging.getLogger(__name__)

_client: Optional[AsyncOpenAI] = None
MODEL = "text-embedding-3-small"
DIMENSIONS = 1536


def _get_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        _client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
    return _client


async def embed_text(text: str) -> list[float] | None:
    """Embed a single text string. Returns a 1536-dim vector or None on failure."""
    try:
        client = _get_client()
        response = await client.embeddings.create(
            model=MODEL,
            input=text[:8000],  # text-embedding-3-small max is ~8k tokens
        )
        return response.data[0].embedding
    except Exception:
        logger.exception("Embedding failed for text: %s", text[:50])
        return None


async def embed_texts(texts: list[str]) -> list[list[float] | None]:
    """Embed multiple texts in a single batch call. Returns list of vectors."""
    if not texts:
        return []
    try:
        client = _get_client()
        response = await client.embeddings.create(
            model=MODEL,
            input=[t[:8000] for t in texts],
        )
        return [d.embedding for d in response.data]
    except Exception:
        logger.exception("Batch embedding failed for %d texts", len(texts))
        return [None] * len(texts)
