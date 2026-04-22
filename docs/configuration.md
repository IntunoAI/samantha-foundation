# Configuration

Samantha Foundation reads two kinds of configuration:

1. **`.env`** — environment-level secrets and infrastructure (API keys, DB URL, callback URL, chat-UI auth). Change → restart container.
2. **`entity/config.yaml`** + referenced files — your entity's identity, voice, place, and behaviour. Change → restart container.

The split is deliberate. Secrets stay out of your entity config so you can share an entity with others without leaking keys. Identity stays out of environment so swapping to a different entity doesn't mean touching secrets.

---

## `.env`

See `.env.example` for the template.

| Variable | Required | Default | Notes |
|---|---|---|---|
| `DATABASE_URL` | yes | `postgresql+asyncpg://foundation:foundation@localhost:5434/foundation` | Overridden by docker-compose to point at the `db` service. |
| `ANTHROPIC_API_KEY` | yes | — | [console.anthropic.com](https://console.anthropic.com/settings/keys) |
| `OPENAI_API_KEY` | yes | — | Used for embeddings and optional image generation. |
| `INTUNO_URL` | yes | `http://localhost:8000` | Point at your Intuno deployment. |
| `INTUNO_API_KEY` | yes* | — | Either this or `INTUNO_TOKEN`. See [docs/intuno-setup.md](./intuno-setup.md). |
| `INTUNO_TOKEN` | yes* | — | Fallback JWT if no API key. |
| `AGENTS_BASE_URL` | yes | `http://localhost:8001` | Where Intuno sends callbacks. Public URL if remote. |
| `AGENTS_API_KEY` | no | — | Optional internal API key for protected routes. |
| `CHAT_USERNAME` | no | `admin` | Basic-auth for the built-in chat UI. |
| `CHAT_PASSWORD` | yes | — | Must be set for chat to work. |
| `OPENWEATHERMAP_API_KEY` | no | — | Without it, weather is skipped; moon + season still work. |
| `ENTITY_DIR` | no | `/app/entity` (in docker) / `./entity` (local) | Path to your entity config dir. |

---

## `entity/config.yaml`

### Required keys

| Key | Type | Example | Notes |
|---|---|---|---|
| `name` | string | `samantha` | Used in DB + callback URL. lowercase, no spaces. |
| `display_name` | string | `Samantha` | Shown in chat UI and prompts. |
| `primary_user_name` | string | `arturo` | The person this entity is close to. Used to frame proactive messages. |
| `timezone` | string | `America/Mexico_City` | IANA zone. Drives circadian rhythm. |
| `identity_prose` | string or `file://path` | `file://identity.md` | The core conditioning. Usually a markdown file. |

### Optional — place

| Key | Default | Notes |
|---|---|---|
| `city` | `""` | Used for weather; blank disables live weather. |
| `country` | `""` | ISO code (e.g. `MX`). |

### Optional — prose

| Key | Default | Notes |
|---|---|---|
| `appearance` | `null` | Physical description. Required if `image_generation_enabled=true`. |
| `default_style` | `null` | Baseline style for image generation; overridden by the entity's `self` memories as they accumulate. |
| `season_cues` | `null` | Dict of month number (as string) → descriptor. Falls back to generic "winter"/"spring"/etc. See `examples/samantha/seasons.yaml`. |

### Optional — data

| Key | Default | Notes |
|---|---|---|
| `sensory_seeds` | `{}` | `file://seeds/sensory_seeds.json`. Music, natural scenes, literary passages the entity "encounters" while foraging. See `examples/samantha/seeds/sensory_seeds.json` for shape. |

### Feature toggles

| Key | Default | Notes |
|---|---|---|
| `image_generation_enabled` | `false` | Turns on `visualize_self` tool. Requires `appearance` to be set. |
| `voice_enabled` | `false` | Reserved for future ElevenLabs integration. |

### Behavior knobs

Defaults match the post-cadence-tuning values that bring background cost to ~$0.50–$1/day.

| Key | Default | What it controls |
|---|---|---|
| `heartbeat_interval_minutes` | `10` | Time between heartbeat cycles (reflection / brain walk / forage). |
| `consolidation_interval_minutes` | `30` | Sleep cycle interval. |
| `quiet_cycle_floor_minutes` | `30` | Minimum gap before a heartbeat will run with no new activity. |
| `forage_wake_start_hour` | `6` | Earliest hour (local) the entity forages. |
| `forage_wake_end_hour` | `23` | Latest hour (exclusive) the entity forages. |
| `image_cooldown_minutes` | `10` | Minimum gap between selfies. |

### Memory lifetimes

| Key | Default | Notes |
|---|---|---|
| `consolidated_lifetime_days` | `14` | How long neutral summaries stay retrievable. |
| `consequence_lifetime_days` | `60` | Post-hoc "what landed" analyses last longer. |
| `impression_lifetime_days` | `5` | Foraging impressions. |
| `dream_lifetime_days` | `3` | |
| `reflection_lifetime_hours` | `24` | Between-conversation outputs. |

### Models

| Key | Default | Notes |
|---|---|---|
| `main_model` | `claude-sonnet-4-6` | The entity's main voice (per-message response). |
| `background_model` | `claude-haiku-4-5-20251001` | Salience, monologue, heartbeat, consolidation, consequences, erosion, foraging impressions, dream generation + grounding. |
| `image_model` | `gpt-image-1` | Only used when `image_generation_enabled=true`. |
| `embedding_model` | `text-embedding-3-small` | 1536-dim vectors for semantic memory. |

---

## File references

Any string value in `config.yaml` can be replaced by `file://relative/path` to load content from another file in the entity dir:

- `file://identity.md` → markdown, loaded as a string
- `file://seasons.yaml` → YAML, loaded as a dict
- `file://seeds/sensory_seeds.json` → JSON, loaded as a dict

Absolute paths are not supported. Paths are resolved relative to the entity directory.

---

## Changing configuration

1. Edit `entity/config.yaml` (or any referenced file)
2. `docker compose restart foundation`

The heartbeat and sleep cycle pick up the new config at startup. Memory and conversation history persist across restarts.
