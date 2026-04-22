import sys
from pathlib import Path

from logging.config import fileConfig

from sqlalchemy import create_engine
from sqlalchemy import pool

from alembic import context

# Add project root to path so 'agents' package is found
_project_root = Path(__file__).resolve().parents[1]
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from foundation.core.settings import settings
from foundation.models.base import Base

# Import all models so they register with Base.metadata (required for autogenerate)
from foundation.models.memory import AgentMemory  # noqa: F401
from foundation.models.conversation import ConversationMessage  # noqa: F401
from foundation.models.scheduled_task import ScheduledTask  # noqa: F401

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Use project settings, convert async URL to sync for Alembic
url = settings.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql+psycopg://")

target_metadata = Base.metadata

# Debug: uncomment to verify models when autogenerate produces empty migrations
# import logging
# logging.basicConfig(level=logging.DEBUG)
# logging.getLogger("alembic").setLevel(logging.DEBUG)
# print("DEBUG: Tables in target_metadata:", list(target_metadata.tables.keys()))

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    connectable = create_engine(url, poolclass=pool.NullPool)

    with connectable.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
