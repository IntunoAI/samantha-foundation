"""Entity callback route — single entity per deployment.

Intuno POSTs to `/agents/{entity_name}/callback` when delivering a
message. We validate the name matches the loaded entity config and
hand off to the EntityAgent.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from foundation.core.entity_config import get_entity
from foundation.database import get_db
from foundation.entity.agent import EntityAgent
from foundation.schemas.callback import (
    NetworkCallbackRequest,
    NetworkCallbackResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/agents", tags=["Entity"])


@router.post("/{entity_name}/callback", response_model=None)
async def network_callback(
    entity_name: str,
    data: NetworkCallbackRequest,
    session: AsyncSession = Depends(get_db),
) -> NetworkCallbackResponse | JSONResponse:
    """Accept a network callback from Intuno, route to the loaded entity."""
    entity = get_entity()
    if entity_name != entity.name:
        logger.warning(
            "Callback arrived for unknown entity %r (this deployment serves %r)",
            entity_name, entity.name,
        )
        raise HTTPException(
            status_code=404,
            detail=f"Entity '{entity_name}' not found on this deployment",
        )

    agent = EntityAgent(session)
    result = await agent.handle(data)

    if result.get("channel") == "call":
        return JSONResponse({"response": result["content"]})

    return NetworkCallbackResponse(
        message_id=data.message_id,
        agent_name=entity.name,
        content=result["content"],
    )
