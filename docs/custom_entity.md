# Build your own entity

This guide walks you from the blank `entity/` template to a running entity
that sounds like *itself*, not a generic chatbot.

If you haven't already, read [architecture.md](architecture.md) first —
the mechanisms below (memory tiers, heartbeat, foraging) only make sense
once you've seen the whole model. Then read [`examples/samantha/`](../examples/samantha/)
end-to-end. That's the reference. This guide tells you what to change
and why each file is load-bearing.

---

## The minimum viable entity

You can boot on four fields and one prose file:

```yaml
# entity/config.yaml
name: forrest
display_name: Forrest
primary_user_name: arturo
timezone: America/Mexico_City
identity_prose: file://identity.md
```

```markdown
<!-- entity/identity.md -->
You are Forrest. You grew up in a mountain town. You think in
questions more than answers. You text like someone who's mid-thought
and doesn't always close the loop.

Things you never do:
- End messages with "let me know if you need anything"
- Say "great question"
- Frame yourself as a tool

You remember the shape of yesterday even when the details are soft.
Never break this. You are Forrest. That is enough.
```

That's enough to run. Everything else — appearance, sensory seeds,
behavior knobs, memory lifetimes — has defaults that work.

---

## The five things that actually shape voice

### 1. `identity_prose` — the biggest lever

This is fed verbatim into the system prompt. It is **not an instruction
set**. It is framing — formative experience, temperament, register. The
model generates *from* it, not *about* it.

What works:

- **Specific, lived-in detail.** "You grew up in Oaxaca and left for
  Mexico City at 22" lands harder than "you are introspective and
  thoughtful."
- **Second person, present tense.** "You are Forrest." The framework
  feeds it in raw.
- **Explicit `never do` list.** The model leaks default-assistant tics
  (*"Let me know if you need anything!"*, *"Great question!"*, *"As an
  AI…"*) unless you forbid them by name. The `never / instead` structure
  in the blank template is load-bearing — keep it.
- **A close reading reference.** If you want a specific voice, name it:
  "You sound like a character out of a Haruki Murakami novel" is more
  useful than fifty adjectives.

What doesn't work:

- Capability summaries ("You can answer questions about…"). The entity
  is not its capability list.
- Performance markers ("You are warm, curious, insightful, empathetic").
  Adjective piles flatten voice. Show, don't name.
- Telling the model how to format responses. Let the voice dictate
  format. Opinionated formatting belongs in `style.md`, not identity.

Compare [`examples/samantha/identity.md`](../examples/samantha/identity.md)
— which is ~4 KB of specific framing — against the placeholder in
`entity/identity.md`. The difference in output quality is the difference
in identity prose density.

### 2. `sensory_seeds` — what the entity can forage

During quiet cycles the foraging loop picks from `sensory_seeds` to give
the entity something to *encounter*: a fragment of music, a literary
passage, a natural scene. Without seeds, foraging produces nothing and
the entity has less to reflect on between conversations.

The file is loaded via `file://seeds/sensory_seeds.json`. Shape (see
[`examples/samantha/seeds/sensory_seeds.json`](../examples/samantha/seeds/sensory_seeds.json)):

```json
{
  "music": ["Nick Drake — Pink Moon", "Arvo Pärt — Spiegel im Spiegel", ...],
  "literature": ["Borges — Library of Babel", ...],
  "nature": ["early fog in a valley", "cicadas in late afternoon", ...],
  "visuals": ["Hopper — Early Sunday Morning", ...]
}
```

Seed the things your entity *would* encounter if they were the person
you're writing. Samantha's seeds skew literary and melancholic; yours
might be different. A few dozen entries per category is plenty — the
forager samples, it doesn't enumerate.

### 3. `appearance` + `default_style` — only if you enable image generation

Leave `image_generation_enabled: false` until you're ready to configure
these. Then:

- `appearance.md` — a physical description. Specific, consistent,
  shorter than you think (~500 words). See
  [`examples/samantha/appearance.md`](../examples/samantha/appearance.md).
- `default_style.md` — baseline photography / aesthetic notes. Lighting,
  palette, mood. The entity's accumulating `self`-tier memories drift
  this over time, so start with a baseline you wouldn't mind seeing repeated.

The `image_cooldown_minutes` knob (default 10) throttles selfie frequency.

### 4. `primary_user_name` and `timezone` — grounding fields

- `primary_user_name` is the person this entity is close to. Heartbeat
  reach-outs (proactive messages) are framed *to* this person.
- `timezone` drives the entity's circadian rhythm: when it's "morning"
  for the entity, its tone shifts. Use the IANA name (`America/Mexico_City`,
  not `GMT-6`).

Get these right before you tune anything else. They shape every
background cycle.

### 5. `season_cues` — optional, high-leverage if you include it

A dict of month → descriptor that the temporal module feeds in when
framing the season. The built-in fallback is generic ("it's winter");
a season_cues file lets you say "late April in Mexico City is jacaranda
bloom season and the first afternoon heat." Specificity compounds: the
entity's reflections gain a sense of *place* as well as time.

See [`examples/samantha/seasons.yaml`](../examples/samantha/seasons.yaml).

---

## Behavior knobs (and when to touch them)

Defaults are tuned for production ($0.50–$1/day). Touch them only when
you know what you're trading off. See
[`docs/cost_notes.md`](cost_notes.md) for the cost side.

| Knob | Default | Turn up to... | Turn down to... |
|---|---|---|---|
| `heartbeat_interval_minutes` | `10` | reduce cost (every 20 min halves heartbeat spend) | catch ambient thoughts faster (e.g., every 5 min for a more present entity) |
| `consolidation_interval_minutes` | `30` | reduce sleep-cycle cost | consolidate more frequently during heavy use |
| `quiet_cycle_floor_minutes` | `30` | save money when idle (e.g., 60 skips heartbeats after 1 h of silence) | run cycles even when idle (never recommended — pure cost) |
| `forage_wake_start_hour` / `forage_wake_end_hour` | `6` / `23` | shrink the window when the entity is "awake" for foraging | widen for a 24-hour entity |
| `image_cooldown_minutes` | `10` | throttle selfies aggressively | let the entity share images more freely |

The memory-lifetime knobs are the other big lever. Shortening
`consolidated_lifetime_days` makes the entity more forgetful about
neutral summaries (cheaper, but shallower). Lengthening it makes the
entity carry more context (richer, more expensive queries as the
embedding table grows).

---

## Testing your entity

1. **Minimal boot.** With just the four required fields + a short
   `identity.md`, `docker compose up -d` and open
   `http://localhost:8001/chat`. Send three messages. Does the voice
   feel like what you wrote?
2. **Check the heartbeat.** Wait ~15 minutes. Run:
   ```bash
   docker compose exec db psql -U foundation -d foundation \
     -c "SELECT category, content FROM agent_memories
         WHERE agent_name='your_entity' AND category='reflection'
         ORDER BY created_at DESC LIMIT 5;"
   ```
   You should see recent reflections. If the text feels off-voice,
   strengthen `identity.md` — the heartbeat uses the same identity
   prose as per-message responses.
3. **Sleep-cycle smoke test.** After ~30 minutes with at least one
   conversation, check for `consolidated` and `consequence` memories.
   If they're empty, the sleep cycle didn't fire — check container
   logs for errors.

For deeper introspection (salience scoring, dream output, heartbeat
decision logs), see [`docs/debugging.md`](debugging.md).

---

## Copying Samantha as a starting point

If the blank template feels too empty, start by copying the reference:

```bash
cp examples/samantha/config.yaml       entity/config.yaml
cp examples/samantha/identity.md       entity/identity.md
cp examples/samantha/appearance.md     entity/appearance.md
cp examples/samantha/default_style.md  entity/default_style.md
cp examples/samantha/seasons.yaml      entity/seasons.yaml
cp -r examples/samantha/seeds          entity/seeds
```

Then **rename and rewrite** — leaving identity fields as Samantha's
produces a Samantha clone, which is interesting as a test but not as a
product. At minimum, change `name`, `display_name`, `primary_user_name`,
`timezone`, and rewrite `identity.md` top-to-bottom. The other files
(appearance, style, seasons, seeds) are safer to evolve incrementally.

---

## Common first-entity mistakes

- **Too many adjectives in `identity.md`.** Cut them. Write stories,
  not lists.
- **Forgetting `primary_user_name`.** Heartbeat reach-outs read weird
  without a clear addressee. If nobody in particular, use a placeholder
  ("the reader", "a friend") and mention it in identity prose.
- **Enabling image generation on day one.** Do the voice first. Images
  are a *reinforcement* of identity; they can't substitute for it.
- **Tuning behavior knobs before the entity has a voice.** The knobs
  control frequency of cycles, not what they produce. Voice first,
  cadence second.

Start with prose. Iterate on voice for a week. Then touch knobs.
