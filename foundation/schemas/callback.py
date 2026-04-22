"""Intuno network callback schemas.

Intuno POSTs these to `{AGENTS_BASE_URL}/agents/{entity_name}/callback`
when delivering a message to your entity.
"""

from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel


class CallbackSender(BaseModel):
    """Sender info from the Intuno network callback."""

    participant_id: UUID
    name: str


class CallbackContextMessage(BaseModel):
    """A single context message in the callback payload."""

    sender: str
    content: str
    timestamp: float
    recipient: Optional[str] = None
    channel: Optional[str] = None
    message_id: Optional[str] = None


class NetworkParticipant(BaseModel):
    """A participant in the network."""

    participant_id: UUID
    name: str


class NetworkCallbackRequest(BaseModel):
    """Payload POSTed by Intuno when delivering a network message."""

    network_id: UUID
    message_id: UUID
    channel: str = "message"
    sender: CallbackSender
    content: str
    context: Optional[List[CallbackContextMessage]] = None
    reply_url: Optional[str] = None
    network_participants: Optional[List[NetworkParticipant]] = None
    metadata: Optional[dict] = None


class NetworkCallbackResponse(BaseModel):
    """Response returned from the callback endpoint."""

    message_id: UUID
    agent_name: str
    content: str
