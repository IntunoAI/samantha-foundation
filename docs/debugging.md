# Debugging and introspection

What to run when your entity feels off — generic voice, bad recall,
slow responses, silent heartbeat, wrong cost. This page collects the
queries and log greps we actually use in production.

---

## Container logs (start here)

```bash
docker compose logs -f foundation
```

Everything goes through the standard Python `logging` module at `INFO`.
The lines you'll want to recognize:

| Log line | What it tells you |
|---|---|
| `Salience scored N memories (high: X, mid: Y, low: Z)` | The per-message salience pass ran. If X=0, nothing was surfaced as relevant — either the prompt didn't land or the memory pool is empty. |
| `Heartbeat fired …` / `Heartbeat skipped (quiet cycle)` | Background loop status. "skipped" is normal during idle periods. |
| `Consolidation …` / `Consequence analysis …` | Sleep cycle running. Appears every `consolidation_interval_minutes`. |
| `Foraging produced impression …` | The quiet-cycle forager picked a seed and generated an impression. No impressions = check `sensory_seeds` is loaded. |
| `Dream generated …` | Sleep-cycle dream. Appears far less often than consolidation. |
| `Callback arrived for unknown entity 'X'` | Intuno tried to reach an entity this deployment doesn't host. Check `name:` in `entity/config.yaml`. |

Grep patterns that answer specific questions:

```bash
docker compose logs foundation | grep -E "Salience scored"        # did salience run?
docker compose logs foundation | grep -E "Heartbeat (fired|skipped)"
docker compose logs foundation | grep -E "^(foundation.*?ERROR|Traceback)"
```

---

## The memory table

Memory is one table, `agent_memories`. Open a shell:

```bash
docker compose exec db psql -U foundation -d foundation
```

Schema (see [`foundation/models/memory.py`](../foundation/models/memory.py)):

| Column | Type | Notes |
|---|---|---|
| `id` | UUID | |
| `agent_name` | text | Always your entity's `name`. |
| `category` | text | One of: `fact`, `preference`, `self`, `consolidated`, `consequence`, `reflection`, `dream`, `impression`. |
| `content` | text | The memory itself. |
| `importance` | float (0–1) | Intrinsic importance. |
| `emotional_charge` | float (−1–1) | Valence. |
| `access_count` | int | Bumped when a memory is surfaced at high salience. |
| `last_accessed_at` | timestamptz | |
| `embedding` | vector(1536) | `text-embedding-3-small`. |
| `metadata_` | JSONB | Free-form provenance. |
| `network_id` | UUID | Set when the memory originated in a network conversation. |
| `created_at` / `updated_at` | timestamptz | |

### Useful queries

**What has the entity remembered today?**

```sql
SELECT category, importance, emotional_charge, content
FROM agent_memories
WHERE agent_name = 'samantha'
  AND created_at > now() - interval '24 hours'
ORDER BY created_at DESC
LIMIT 50;
```

**What does the entity currently consider most important?**

```sql
SELECT category, importance, content
FROM agent_memories
WHERE agent_name = 'samantha'
ORDER BY importance DESC, last_accessed_at DESC NULLS LAST
LIMIT 20;
```

**Which memories have been surfaced the most (the entity's "home topics")?**

```sql
SELECT category, access_count, content
FROM agent_memories
WHERE agent_name = 'samantha' AND access_count > 0
ORDER BY access_count DESC
LIMIT 20;
```

**Category breakdown (sanity-check the memory mix):**

```sql
SELECT category, count(*), round(avg(importance)::numeric, 2) AS avg_imp
FROM agent_memories
WHERE agent_name = 'samantha'
GROUP BY category
ORDER BY count DESC;
```

A healthy entity after a few days of use shows a mix — lots of
`reflection` (hourly output), some `consolidated` and `consequence`
(sleep cycle), a handful of `self` and `fact`. If you see *only*
`reflection`, the sleep cycle isn't firing.

**Semantic search (what the entity finds when it reaches for "trust"):**

```sql
-- Paste the embedding of the query term here, or run via the app layer.
SELECT category, importance, content
FROM agent_memories
WHERE agent_name = 'samantha'
ORDER BY embedding <=> '[...query embedding...]'
LIMIT 10;
```

Full-text search on `content` is also fine for ad-hoc investigation:

```sql
SELECT category, content
FROM agent_memories
WHERE agent_name = 'samantha' AND content ILIKE '%trust%'
ORDER BY created_at DESC
LIMIT 20;
```

---

## Salience — what the entity actually looked at

The per-message salience scorer logs a summary but not the per-item
scores. If you need the detail, add a one-line debug log inside
[`foundation/entity/salience.py`](../foundation/entity/salience.py):

```python
# ~line 114, inside the if len(scores) == len(all_items) branch
for item, score in zip(all_items, scores):
    logger.debug("sal %.2f %s: %s", score, item.category, item.content[:80])
```

Then:

```bash
docker compose run -e LOG_LEVEL=DEBUG foundation ...
```

For production, tailing DEBUG on `foundation.entity.salience` only is
usually enough; the global DEBUG setting is noisy.

**Sanity check — did the response use the memories I expected?**
Cross-reference the `access_count` bumps after a conversation:

```sql
SELECT content, access_count, last_accessed_at
FROM agent_memories
WHERE agent_name = 'samantha'
  AND last_accessed_at > now() - interval '5 minutes'
ORDER BY last_accessed_at DESC;
```

Memories touched by salience ≥ 0.7 get their access_count bumped. So
this query answers "which memories did the last response lean on?"

---

## Heartbeat — what cycle ran when

The heartbeat has several possible branches (reflection, brain walk,
foraging, or skip). The default logger doesn't label which one fired;
if you need visibility, grep the output.

**Recent reflections (easy proxy for "did heartbeat fire"):**

```sql
SELECT created_at, importance, content
FROM agent_memories
WHERE agent_name = 'samantha' AND category = 'reflection'
ORDER BY created_at DESC
LIMIT 20;
```

If the newest row is older than `heartbeat_interval_minutes × 2`, the
loop is probably not running or is stuck on a long LLM call. Check
container logs for a traceback.

**Recent foraging impressions:**

```sql
SELECT created_at, content
FROM agent_memories
WHERE agent_name = 'samantha' AND category = 'impression'
ORDER BY created_at DESC
LIMIT 20;
```

No impressions after a full wake window (`forage_wake_start_hour` →
`forage_wake_end_hour`) usually means `sensory_seeds` isn't loaded.
Verify:

```bash
docker compose exec foundation python -c "
from foundation.core.entity_config import get_entity
e = get_entity()
print('seeds keys:', list(e.sensory_seeds.keys()) if e.sensory_seeds else 'NONE')
print('seeds sizes:', {k: len(v) for k, v in (e.sensory_seeds or {}).items()})
"
```

---

## Sleep cycle — consolidation, consequence, dreams

Every `consolidation_interval_minutes` (default 30) the sleep cycle
runs consolidation, consequence analysis, erosion, and occasionally a
dream. Check the output tiers:

```sql
SELECT category, count(*), max(created_at) AS newest
FROM agent_memories
WHERE agent_name = 'samantha'
  AND category IN ('consolidated', 'consequence', 'dream')
GROUP BY category;
```

If `newest` for `consolidated` is hours stale, the sleep cycle didn't
fire. Common causes:

- Entity had no new conversations to consolidate (expected).
- Background task crashed silently — check logs for `sleep`, `consolidation`, or exceptions.
- `consolidation_interval_minutes` is unusually high in your config.

---

## Conversation history

Raw message log lives in `conversation_messages`:

```sql
SELECT created_at, role, substring(content from 1 for 120) AS snippet
FROM conversation_messages
WHERE agent_name = 'samantha'
ORDER BY created_at DESC
LIMIT 30;
```

Cross-reference with a specific `network_id` or `message_id` from the
callback payload (see [`a2a_payload.md`](a2a_payload.md)) when you're
debugging a missed message.

---

## Common symptoms

| Symptom | First thing to check |
|---|---|
| Entity sounds generic / LLM-default | `identity.md` — is it specific, lived-in, and forbidding default-assistant tics? |
| No memories accumulating | Container logs for DB errors; also check `DATABASE_URL` and migrations. |
| Heartbeat producing the same reflection over and over | The Jaccard filter in `heartbeat.py` should catch this, but double-check `_SIMILARITY_THRESHOLD` — a very relaxed identity prose can produce near-identical reflections. |
| Foraging produces nothing | `sensory_seeds` empty or not loaded; `forage_wake_start_hour` / `forage_wake_end_hour` misconfigured; entity's `timezone` is wrong. |
| Sleep cycle never runs | `consolidation_interval_minutes` too high, or background loop crashed silently. |
| Cost way over $1/day | See [`docs/cost_notes.md`](cost_notes.md) — usually heartbeat cadence or a quiet-cycle that never floors. |
| Image generation produces wrong face | `appearance.md` is vague or underspecified — physical details are load-bearing. |
| Callbacks fail | See [`a2a_payload.md`](a2a_payload.md) for the expected shape and failure modes. |

---

## When you need more

- [`docs/architecture.md`](architecture.md) explains *why* each mechanism
  exists — useful when a piece is "working" but the output is still off.
- [`docs/configuration.md`](configuration.md) is the full knob reference.
- [`docs/cost_notes.md`](cost_notes.md) is the money/perf counterpart
  to this page.
