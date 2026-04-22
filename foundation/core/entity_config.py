"""Entity configuration — identity, personality, place, and behavior knobs.

An entity is defined by its `config.yaml` plus referenced markdown and
JSON files in the entity directory. The config is loaded once at
application startup and made available via `get_entity()`.

See `examples/samantha/` for a full reference config.
See `docs/configuration.md` for every key with defaults.
"""

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EntityConfig:
    """Frozen snapshot of the entity's configuration, loaded at startup."""

    # ── Required ────────────────────────────────────────
    name: str                             # agent_name in DB + callback URL (e.g. "samantha")
    display_name: str                     # shown in UI and prompts (e.g. "Samantha")
    primary_user_name: str                # e.g. "arturo" — the person this entity is close to
    timezone: str                         # IANA zone, e.g. "America/Mexico_City"
    identity_prose: str                   # the core "who you are" conditioning

    # ── Optional place ──────────────────────────────────
    city: str = ""                        # e.g. "Mexico City" — blank disables weather
    country: str = ""                     # ISO code, e.g. "MX"

    # ── Optional prose ──────────────────────────────────
    appearance: str | None = None         # physical description; None disables images
    default_style: str | None = None      # default style preferences for image gen
    season_cues: dict[str, str] | None = None  # month → descriptor (e.g. "3": "spring...")

    # ── Data ────────────────────────────────────────────
    sensory_seeds: dict = field(default_factory=dict)  # music / scenes / passages

    # ── Feature toggles ─────────────────────────────────
    image_generation_enabled: bool = False
    voice_enabled: bool = False           # reserved for future ElevenLabs integration

    # ── Behavior knobs (defaults match post-cadence-tuning values) ──
    heartbeat_interval_minutes: int = 10
    consolidation_interval_minutes: int = 30
    quiet_cycle_floor_minutes: int = 30
    forage_wake_start_hour: int = 6
    forage_wake_end_hour: int = 23

    # ── Memory lifetimes ────────────────────────────────
    consolidated_lifetime_days: int = 14
    consequence_lifetime_days: int = 60
    impression_lifetime_days: int = 5
    dream_lifetime_days: int = 3
    reflection_lifetime_hours: int = 24

    # ── Image cooldown ──────────────────────────────────
    image_cooldown_minutes: int = 10

    # ── Models ──────────────────────────────────────────
    main_model: str = "claude-sonnet-4-6"
    background_model: str = "claude-haiku-4-5-20251001"
    image_model: str = "gpt-image-1"
    embedding_model: str = "text-embedding-3-small"


# ── Loader ──────────────────────────────────────────────

_REQUIRED_KEYS = ("name", "display_name", "primary_user_name", "timezone")


def _resolve(raw: Any, entity_dir: Path) -> Any:
    """Resolve a `file://path` reference to the file contents.

    Strings starting with `file://` are replaced with the referenced
    file's contents. Markdown → str. JSON → parsed dict/list.
    YAML → parsed dict. Anything else is returned untouched.
    """
    if not isinstance(raw, str) or not raw.startswith("file://"):
        return raw

    rel = raw.removeprefix("file://")
    path = (entity_dir / rel).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Entity config references missing file: {path}")

    suffix = path.suffix.lower()
    text = path.read_text()
    if suffix == ".json":
        return json.loads(text)
    if suffix in (".yaml", ".yml"):
        return yaml.safe_load(text)
    # Treat everything else (.md, .txt, no extension) as plain text
    return text.rstrip()


def load_entity_config(entity_dir: Path) -> EntityConfig:
    """Load entity/config.yaml, resolve file:// references, return EntityConfig."""
    entity_dir = Path(entity_dir).resolve()
    config_path = entity_dir / "config.yaml"
    if not config_path.is_file():
        raise FileNotFoundError(
            f"No entity config at {config_path}. "
            f"Start from examples/samantha or see docs/configuration.md."
        )

    raw = yaml.safe_load(config_path.read_text()) or {}

    # Validate required keys
    missing = [k for k in _REQUIRED_KEYS if not raw.get(k)]
    if missing:
        raise ValueError(
            f"Entity config at {config_path} is missing required keys: {missing}"
        )

    # Resolve file references
    resolved = {k: _resolve(v, entity_dir) for k, v in raw.items()}

    # Validate identity prose is non-empty (it is load-bearing)
    if not resolved.get("identity_prose"):
        raise ValueError(
            f"Entity config at {config_path} has no identity_prose. "
            f"Either inline the prose or reference a markdown file."
        )

    # Normalise season_cues keys to strings (YAML may parse ints)
    if resolved.get("season_cues"):
        resolved["season_cues"] = {str(k): v for k, v in resolved["season_cues"].items()}

    # Drop unknown keys to avoid EntityConfig() choking
    known = {f for f in EntityConfig.__dataclass_fields__}
    clean = {k: v for k, v in resolved.items() if k in known}

    return EntityConfig(**clean)


# ── Module-level singleton ──────────────────────────────

_entity: EntityConfig | None = None


def set_entity(cfg: EntityConfig) -> None:
    """Install the loaded entity config. Called once at lifespan startup."""
    global _entity
    _entity = cfg


def get_entity() -> EntityConfig:
    """Return the currently loaded entity config, or raise if not loaded."""
    if _entity is None:
        raise RuntimeError(
            "EntityConfig not loaded. Call load_entity_config() at app startup."
        )
    return _entity
