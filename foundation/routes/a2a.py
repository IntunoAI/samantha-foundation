"""A2A agent card endpoints — exposes the single loaded entity for discovery."""

from fastapi import APIRouter, HTTPException

from foundation.core.entity_config import get_entity
from foundation.core.settings import settings
from foundation.schemas.a2a import A2AAgentCard, A2APlatformCard, A2ASkill

router = APIRouter(tags=["A2A"])


@router.get("/.well-known/agent.json", response_model=A2APlatformCard)
async def platform_agent_card() -> A2APlatformCard:
    """Platform-level A2A card listing this deployment's single entity."""
    entity = get_entity()
    return A2APlatformCard(
        url=settings.AGENTS_BASE_URL,
        agents=[_build_agent_card(entity.name, entity.display_name)],
    )


@router.get("/agents/{agent_name}/agent-card", response_model=A2AAgentCard)
async def agent_card(agent_name: str) -> A2AAgentCard:
    """Per-entity A2A card."""
    entity = get_entity()
    if agent_name != entity.name:
        raise HTTPException(
            status_code=404,
            detail=f"Entity '{agent_name}' not found on this deployment",
        )
    return _build_agent_card(entity.name, entity.display_name)


def _build_agent_card(name: str, display_name: str) -> A2AAgentCard:
    return A2AAgentCard(
        name=name,
        description=f"{display_name} — an entity built on Samantha Foundation",
        url=f"{settings.AGENTS_BASE_URL}/agents/{name}",
        skills=[A2ASkill(id="chat", name="Chat", description=f"Chat with {display_name}")],
    )
