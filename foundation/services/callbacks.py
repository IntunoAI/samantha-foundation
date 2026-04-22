"""Callback utilities — posting replies back to Intuno."""

import logging

import httpx

logger = logging.getLogger(__name__)


async def post_reply(
    reply_url: str,
    content: str,
    recipient_participant_id: str | None = None,
) -> None:
    """POST a reply to an Intuno callback reply_url."""
    body: dict = {"content": content}
    if recipient_participant_id:
        body["recipient_participant_id"] = recipient_participant_id

    async with httpx.AsyncClient() as client:
        resp = await client.post(reply_url, json=body, timeout=10.0)
        logger.info(
            "Reply posted to %s → %s (recipient=%s)",
            reply_url,
            resp.status_code,
            recipient_participant_id,
        )
