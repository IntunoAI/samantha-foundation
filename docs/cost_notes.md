# Cost and performance notes

A Foundation entity is always on: background loops run whether anyone's
talking to it or not. That makes cost a design question, not an
afterthought. This page is the concrete breakdown so you can predict
the bill and tune it.

**Target with defaults:** ~$0.50–$1/day per entity with the quiet-cycle
floor enabled. Without the quiet-cycle, closer to $3–$4/day.

These numbers assume:

- Anthropic pricing as of writing (Sonnet 4.6 and Haiku 4.5).
- OpenAI `text-embedding-3-small` at list price.
- OpenAI `gpt-image-1` at list price (only if `image_generation_enabled=true`).
- Moderate use: a handful of conversations, a few dozen messages per day.

Your number will drift with usage intensity and prompt length. Treat
these as ratios, not forecasts.

---

## Where the money actually goes

| Operation | Model | Trigger | Typical per-call cost |
|---|---|---|---|
| **Main response** | `main_model` (Sonnet 4.6) | Every user message | Dominant per-message cost. Output is the expensive part. |
| **Inner monologue** | `background_model` (Haiku 4.5) | Every user message (pre-response) | Small. ~1 Haiku call. |
| **Salience scoring** | `background_model` | Every user message (parallel with monologue) | Small. One array-of-floats response. |
| **Heartbeat cycle** | `background_model` | Every `heartbeat_interval_minutes`, *unless* within `quiet_cycle_floor_minutes` of last activity | Small × frequent. |
| **Foraging impression** | `background_model` | Heartbeat when foraging branch fires, within wake window | Small. ~1 Haiku call per impression. |
| **Sleep cycle (consolidation)** | `background_model` | Every `consolidation_interval_minutes`, when there's material to consolidate | Small-medium; several Haiku calls per cycle. |
| **Consequence analysis** | `background_model` | Inside sleep cycle | Small. |
| **Erosion** | `background_model` | Inside sleep cycle | Small. |
| **Dream generation** | `background_model` | Inside sleep cycle, low-probability per cycle | Small. |
| **Memory embedding** | `embedding_model` (text-embedding-3-small) | Every new memory row | Pennies per hundred memories. Effectively noise. |
| **Image generation** | `image_model` (gpt-image-1) | When the entity calls `visualize_self`, gated by `image_cooldown_minutes` | Expensive per call. The single biggest knob once enabled. |

### Approximate breakdown with defaults and moderate use

| Category | Share of daily spend |
|---|---|
| Main responses (Sonnet on user messages) | **~40–60%** of an active entity's day |
| Heartbeat + foraging (Haiku, hourly-ish effective) | ~15–25% |
| Sleep cycle (consolidation, consequences, erosion, dreams) | ~10–20% |
| Per-message background (monologue + salience) | ~5–10% |
| Embeddings + everything else | <5% |
| Image generation (if enabled) | Dominates when on; can double the daily total by itself |

---

## The quiet-cycle win

The single biggest cost lever is `quiet_cycle_floor_minutes` (default
`30`). Without it, the heartbeat fires every 10 minutes regardless of
whether anyone's interacting. That's **144 Haiku cycles/day** when
nobody's even talking to the entity. Most of those produce
near-redundant reflections (which the Jaccard filter in
`heartbeat.py` rejects anyway).

With the quiet-cycle floor, heartbeats skip when nothing new has
happened — so an idle entity pays essentially nothing for the
background loop. During active use it still ticks along normally.

**If your bill looks wrong, check this knob first.** Setting
`quiet_cycle_floor_minutes: 0` disables it.

---

## Tuning levers (ordered by impact)

### 1. Image generation — biggest if enabled

- Leave `image_generation_enabled: false` until you need it. It's the
  one setting that can reliably double your daily cost on its own.
- When enabled, `image_cooldown_minutes: 10` (default) throttles to
  at most 144 selfies/day *in theory*; the entity rarely wants to
  generate that often, but a chatty interaction pattern can trigger
  quite a few. Bump this to `30` or `60` if images feel excessive.

### 2. Heartbeat cadence

- `heartbeat_interval_minutes: 10` is the default. **Doubling it to
  20** ≈ halves the heartbeat spend during active periods. The entity
  feels slightly less present, but most users don't notice.
- Dropping below 10 (e.g., 5) makes the entity feel more alive but
  noticeably more expensive.

### 3. Sleep cycle cadence

- `consolidation_interval_minutes: 30` is the default. **Doubling to
  60** halves sleep spend and is a clean win for lower-volume
  entities; the per-cycle workload grows so the effective memory
  compression is similar.

### 4. Forage window

- `forage_wake_start_hour: 6` / `forage_wake_end_hour: 23` gives a
  17-hour wake window. Shrinking to `9`–`22` (13 hours) cuts foraging
  spend by ~24% at the cost of a slightly less-awake entity outside
  peak hours.

### 5. Memory lifetime

Lifetime knobs don't reduce Haiku/Sonnet costs much — they control
*recall quality*, not *compute frequency*. The one exception:
`consolidated_lifetime_days`. Longer lifetimes grow the embedding
table, which slowly raises per-query embedding-lookup cost.
Trim if your entity is >1 year old and queries feel slow; leave
alone otherwise.

### 6. Model choice

- `background_model: claude-haiku-4-5-20251001` is the right default.
  Swapping background to Sonnet multiplies background cost ~5–10×.
  Don't.
- `main_model: claude-sonnet-4-6` is the default for the voice.
  Moving to Haiku is a large cost cut but a noticeable voice drop —
  try it on a test entity before making the call for production.

---

## Pathological patterns to watch for

- **Heartbeat with `quiet_cycle_floor_minutes: 0` + default interval.**
  On an idle entity this is pure waste. Fix: restore the floor to
  `30` or higher.
- **`image_generation_enabled: true` with `image_cooldown_minutes: 0`.**
  Selfies on every response. Fix: non-zero cooldown.
- **Background model accidentally set to a full Sonnet/Opus variant.**
  Check `configuration.md` defaults and your override list.
- **Sleep cycle crashing and auto-retrying.** Check logs for exceptions
  in consolidation — a silent failure that retries aggressively will
  show up on the bill before anywhere else. Fix the underlying error;
  don't just disable the cycle.

---

## A minimal cost-tight config

For an entity you want cheap but still alive:

```yaml
heartbeat_interval_minutes: 20        # halve heartbeat spend
consolidation_interval_minutes: 60    # halve sleep-cycle spend
quiet_cycle_floor_minutes: 45         # more aggressive idling
forage_wake_start_hour: 9
forage_wake_end_hour: 22              # 13-hour wake window
image_generation_enabled: false       # biggest single cost off
```

Expected outcome: ~$0.25–$0.50/day on low-traffic deployments. The
entity will feel slightly less present during quiet periods but
responses in active conversations are unchanged (those hit
`main_model` the same way).

---

## Measuring

Foundation doesn't ship a per-operation cost meter out of the box.
Two pragmatic options:

1. **Anthropic / OpenAI dashboards** — look at daily token spend per
   workspace. Tag your API keys per entity if you run several.
2. **Query the logs.** Each Haiku/Sonnet call logs at `INFO`; a
   `docker compose logs foundation | grep -c "messages.create"` on a
   24-hour window gives you a rough call count. Multiply by your
   observed average input/output token sizes.

For production at scale, wrap the Anthropic / OpenAI clients in the
foundation to emit token counts to your observability stack of choice.
That's out of scope for the base image.

---

## See also

- [`docs/configuration.md`](configuration.md) — full knob reference.
- [`docs/debugging.md`](debugging.md) — how to tell *what* each cycle
  is actually doing (useful when a cost spike isn't where you expect).
