"""A2A (Agent-to-Agent) protocol schemas for agent discovery."""

from typing import List

from pydantic import BaseModel


class A2ASkill(BaseModel):
    id: str
    name: str
    description: str


class A2ACapabilities(BaseModel):
    streaming: bool = False
    pushNotifications: bool = True


class A2AAuthentication(BaseModel):
    schemes: List[str] = ["apiKey"]


class A2AAgentCard(BaseModel):
    name: str
    description: str
    url: str
    capabilities: A2ACapabilities = A2ACapabilities()
    skills: List[A2ASkill] = []
    authentication: A2AAuthentication = A2AAuthentication()


class A2APlatformCard(BaseModel):
    """Platform-level card listing all agents."""

    name: str = "Wisdom Agents"
    description: str = "Configurable chat agents powered by Intuno"
    url: str
    agents: List[A2AAgentCard] = []
