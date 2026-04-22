"""Expose routes for the foundation app."""

from foundation.routes.a2a import router as a2a_router
from foundation.routes.chat import router as chat_router
from foundation.routes.entity import router as entity_router
from foundation.routes.health import router as health_router

__all__ = ["a2a_router", "chat_router", "entity_router", "health_router"]
