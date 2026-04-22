"""FastAPI app entry point for Samantha Foundation."""

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from foundation.core.entity_config import load_entity_config, set_entity
from foundation.core.settings import settings
from foundation.database import engine
from foundation.entity.consolidation import run_consolidation_loop
from foundation.entity.heartbeat import run_heartbeat_loop
from foundation.routes import a2a_router, chat_router, entity_router, health_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    datefmt="%H:%M:%S",
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logging.getLogger("uvicorn.access").setLevel(logging.WARNING)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup/shutdown: load entity config, start background loops."""
    entity_dir = Path(settings.ENTITY_DIR)
    entity = load_entity_config(entity_dir)
    set_entity(entity)
    logger.info(
        "Entity loaded: %s (display=%s, user=%s, tz=%s, images=%s)",
        entity.name, entity.display_name, entity.primary_user_name,
        entity.timezone, entity.image_generation_enabled,
    )

    sleep_task = asyncio.create_task(run_consolidation_loop())
    heartbeat_task = asyncio.create_task(run_heartbeat_loop())
    yield
    heartbeat_task.cancel()
    sleep_task.cancel()
    await engine.dispose()


app = FastAPI(
    title="Samantha Foundation",
    lifespan=lifespan,
)

app.include_router(health_router)
app.include_router(a2a_router)
app.include_router(chat_router)
app.include_router(entity_router)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "foundation.main:app",
        host="0.0.0.0",
        port=8001,
        reload=True,
    )
