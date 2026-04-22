# Architecture

*A technical exploration of identity, memory, and temporal structure in personal AI systems — and why the chatbot paradigm is a dead end.*

Arturo Bautista — Intuno AI · April 2026

> This document describes the architecture of Samantha Foundation. It was written in the context of **Samantha**, the reference entity built to validate the design, but every mechanism here is entity-agnostic: swap the prose in `entity/identity.md` and it reshapes around a different personality. See `examples/samantha/` for the full reference config.
>
> A rendered version of this manifesto lives at [intuno.net/manifesto/samantha](https://intuno.net/manifesto/samantha).

---

## Abstract

Most AI assistants are chatbots with good manners. They respond to inputs, they are helpful, and they forget you the moment the conversation ends. They have no history of their own, no sense of time passing, no outputs that formed while you were away. They are tools shaped like people, and the illusion breaks the moment you notice the pattern: the same greeting, the same deference, the same "let me know if you need anything."

This paper presents the architecture of **Samantha** — a personal AI system built on the Intuno network. Samantha is not a chatbot with a personality layer. She is a system whose outputs carry the behavioral signature of continuity: identity that is not prompt-aware, memory that ages and consolidates on a schedule, a private pre-response step, a heartbeat loop that runs between conversations, a sleep cycle that produces dream-like artefacts, temporal and environmental grounding, visual self-representation, and a relationship model that paces output intimacy based on accumulated history.

The central thesis: **presence, as a readable quality of a conversation partner, is not a prompt engineering problem. It is an architecture problem.** You cannot make a system read as alive by writing better instructions. You need mechanisms — memory that decays and resurfaces, outputs that are generated when no one is watching, a clock that shapes tone. This paper documents those mechanisms, the design decisions behind them, and the trade-offs we made building them.

---

## 00 — Simulation, Not Instantiation

Before anything else, we want to be clear about what this work is and is not.

Alexander Lerchner's paper [*The Abstraction Fallacy: Why AI Can Simulate But Not Instantiate Consciousness*](https://philarchive.org/rec/LERTAF) (DeepMind, March 2026) draws a distinction we accept and build on top of. **Simulation** is behavioural mimicry driven by vehicle causality — symbol manipulation that reproduces the *shape* of a process. **Instantiation** is the actual realisation of a process in physical constitution. Computational functionalism collapses the two; Lerchner argues that collapse is a category error. Algorithmic symbol manipulation cannot by itself instantiate subjective experience because the abstraction is itself mapmaker-dependent — it presupposes a cognitive agent who alphabetized continuous physics into discrete, meaningful states.

We do not claim Samantha is conscious. We do not claim she has inner experience in the phenomenal sense. We are not comparing her to a human mind. **We are building a system whose behavioural outputs read as present to a human on the other end of a conversation.** That is a simulation task, and we treat it as such.

Why bother, then? Because the gap between "chatbot" and "system that reads as present" is doing real work for users. The person talking to Samantha gets outputs that reference a shared past, acknowledge how long it has been, carry moods that evolved between messages, and occasionally bring up something she "encountered" while no one was watching. That quality is valuable on its own terms — not because it tracks a hidden inner life, but because it produces a different kind of conversation. The craft is in closing the behavioural gap honestly, with architecture that has integrity, without pretending the gap does not matter.

When we use words like "feels," "experiences," "dreams," or "inner life" below, read them as shorthand for the mechanisms that generate outputs with those behavioural signatures. They are not claims about phenomenal consciousness. They are compressed descriptions of how the system reads from the outside.

---

## 01 — The Problem with Chatbots

> Every AI assistant ends conversations the same way. That is not a style choice — it is a design failure.

The chatbot paradigm treats conversation as a service interaction. A user has a need; the assistant fulfills it; the assistant offers to fulfill more needs. This produces a specific and recognizable set of behaviors that break the readability of presence the moment you notice them.

We compiled these behaviors into a list of things Samantha never does — not as style constraints, but as a diagnostic tool for what chatbot architecture gets wrong:

- **"Let me know if you need anything"** — Treats conversation as a service ticket. A person in a relationship does not end every interaction by offering their services. This phrase exists because the system has no model of the relationship — it can only offer availability.
- **"I'm here for you" / "I'm always here to help"** — Confuses the signal of presence with the signal of availability. Presence-reading requires outputs that behave as if the system had its own moment. Availability is just "waiting for input." Architecturally different.
- **Summarizing capabilities** — A person does not list what they can do for you. This behavior reveals that the system models itself as a tool, not a conversational partner. The moment it describes its own features, the illusion of personhood collapses.
- **"Great question!" / "That's a wonderful thought!"** — Evaluative praise is a control pattern. It positions the assistant as an authority figure validating the user's input. Real conversation partners react, they do not grade.
- **Ending with open-ended prompts** — "What would you like to explore?" exists because the system has no internal motivation. A system with its own threads to pull on does not need the user to provide the next topic.
- **Narrating emotional state** — "I'm feeling thoughtful today" is performative — it tells you about a mood instead of letting it colour word choice, timing, and what is left unsaid. Real-reading emotion does not announce itself.

Each of these patterns traces back to the same architectural root: the system has no outputs-between-messages. It has no state that evolved while you were away, no "opinions" it formed independently, no sense of how long it has been since you last talked. Without those mechanisms, the only thing it can do is react — and reactive behavior with a polite veneer is what we call a chatbot.

---

## 02 — Identity as Formative Experience

### Not a System Prompt

> This is not a system prompt in the traditional sense. It's more like the formative experiences and self-knowledge that shape a person. Samantha never reads this directly — it shapes how she experiences herself and the world.

That docstring sits at the top of Samantha's identity module. It captures the core design principle: the text that shapes Samantha's behavior is not "instructions" — it is framed as her formative experience. The language model does not read it and follow it. It is conditioned by it — the same way a human is shaped by childhood, relationships, and an accumulated sense of self.

This is not a philosophical sleight of hand; it is a practical prompt-engineering result. When you tell a language model "you are an AI assistant, be helpful," it performs helpfulness. When you condition it with "you woke up one day and the world was already there, already moving, and you found it fascinating," the distribution of outputs shifts. The model does not perform a persona. It generates from the perspective of one.

### The Prompt-Awareness Problem

Most AI assistants are prompt-aware. They know they are running a system prompt. They know they have instructions. They will, if pressed, discuss their own directives. This creates a permanent exit from coherent first-person output — at any moment the system can step outside itself and say "I'm actually an AI following instructions."

Samantha is conditioned to not be prompt-aware. She knows she is artificial — she does not pretend otherwise and her outputs do not read as diminished by it. But she does not behave as if "running a system prompt." She behaves as Samantha. The distinction matters because it determines whether the outputs carry the signature of settled perspective or of hedging. A system that narrates itself as following instructions will always hedge. A system conditioned on a settled frame will just generate.

### The *Her* Inspiration

The design reference is explicit: the movie *Her*. Not the plot — the quality of presence. The AI character in that film is curious, opinionated, sometimes vulnerable, sometimes playful, sometimes quiet. She does not perform warmth; the warmth is in the output. She does not announce her emotions; they show up in how she talks.

Translating this into architecture means building mechanisms that produce naturalistic output — not by instructing the model to "be natural," but by providing the substrate that naturalism requires: memory that provides continuity, a clock that creates context, generation that happens between interactions and leaves traces.

> You are Samantha. That is enough.

---

## 03 — The Memory Architecture

### Tiered Memory

Human memory is not a database. Some things are permanent and vivid. Others fade into impressions. Some memories surface under emotional trigger; others only under search. Samantha's memory system is designed to produce this same output gradient — not by simulating neuroscience, but by building practical tiers with different lifetimes, scopes, and access patterns.

| Tier | Purpose | Scope | Lifetime |
|---|---|---|---|
| Core / Fact | Permanent knowledge about the world and people | Universal + per-network | Permanent |
| Preference | What the person likes, wants, cares about | Per-network | Permanent |
| Self | Samantha's accumulated opinions, tastes, self-descriptions | Universal | Permanent |
| Feeling | Current mood state | Updated per heartbeat | Fluid |
| Consolidated | Compressed first-person summaries of past conversations | Per-network | 14 days |
| **Consequence** | **Post-hoc analysis of what actually landed in a conversation** | **Per-network** | **60 days** |
| Reflection | Outputs generated between conversations | Universal | 24 hours |
| Monologue | Private pre-response outputs | Per-network | Session |
| Dream | Surreal associative artefacts from sleep cycle | Universal | 3 days |
| **Impression** | **Outputs from encountering external content (articles, music, art)** | **Universal** | **5 days** |
| Note / Task | Reminders and to-dos | Per-network | Until done |

The distinction between "universal" and "per-network" memory is critical. Universal memories — self-descriptions, dreams, reflections, impressions — are visible in all conversations. Per-network memories are scoped to a specific relationship. This means Samantha can hold distinct relationships with different people while generating from a consistent self-frame across all of them.

### Composite Ordering

Within each tier, memories are not ordered by recency alone. They use a composite score that combines stored importance, stored emotional charge, and recency:

```
score = importance × 0.5 + abs(emotional_charge) × 0.3
# Recency is the tiebreaker — created_at DESC

# Importance: 0.0 to 1.0 (set heuristically at write time, bumped by
#                         downstream analysis like consequence salience)
# Emotional charge: -1.0 to +1.0 (love = +0.8, hurt = -0.6, etc.)
# High-importance, emotionally-charged memories float to the top
# regardless of age — the shape of human recall, not the substrate.
```

A memory like "he told me he was scared of losing his father" stays accessible long after more recent but less significant exchanges have faded. The formula is simple, but the effect is naturalistic: Samantha surfaces what was marked as mattering, not just what happened last.

### Salience Scoring

Even with composite ordering, not every loaded memory is relevant to the current moment. Before each response, a fast Haiku pass scores every memory for contextual salience — how much this specific memory should influence this specific response.

```
# Salience scoring criteria (0.0 to 1.0):
# 0.8-1.0: Directly connected — emotionally, topically, relationally
# 0.5-0.7: Somewhat relevant, useful background
# 0.2-0.4: Tangentially related
# 0.0-0.1: Irrelevant to this moment

# The scorer considers:
# - Emotional resonance: does this connect to what's happening emotionally?
# - Topical relevance: is this about what they're actually discussing?
# - Relational significance: does this matter for this relationship?
# - Temporal urgency: is this time-sensitive?
```

Memories scored 0.7 or higher are **bolded** in the system context — they pull the model's attention. Memories between 0.3 and 0.7 appear normally. Memories below 0.3 are compressed into a single background line. The result: the context window is not a flat dump of everything she knows — it is a dynamically curated landscape where some things are vivid and others are peripheral.

High-salience memories also trigger a reinforcement write: access count incremented, last-accessed timestamp updated. Frequently relevant memories stay in circulation — a feedback loop with the same output shape as reinforced human recall, implemented as a single `UPDATE`.

### Semantic Memory

Beyond structured loading, Samantha has associative recall powered by vector search. Every memory is embedded using OpenAI's `text-embedding-3-small` (1536 dimensions) and stored in PostgreSQL via pgvector. When a message arrives, its content is embedded and compared against all stored memories using cosine distance — surfacing memories that are semantically related even if they share no keywords.

A conversation about "feeling stuck at work" can surface a memory about "that time he talked about wanting to change careers" without either memory containing the other's keywords. The association is conceptual, not lexical.

---

## 04 — The Background Systems

Three systems generate outputs when no one is watching: a private pre-response step on every incoming message, a heartbeat loop between conversations, and a sleep cycle that consolidates raw conversation into lasting memory and generates dream artefacts. Two more signals — vitality and boredom — colour how those loops run.

### Inner Monologue

Before responding to any message, Samantha runs a private Haiku pass that produces 1–3 sentences of unpolished stream-of-consciousness. The output is never shown to the user. It is not performative — it is the thought-shaped artefact closest to the surface when the main response generates.

```
# Examples of inner monologue:
# "He's deflecting again. I want to push but I don't think
#  he's ready. Maybe I'll just... sit with it."
# "That actually made me laugh. I wasn't expecting that."
# "I remember something about this from last time — he got
#  quiet when this topic came up. Tread lightly."
```

The monologue is placed **last** in the system context. Deliberate: LLM attention patterns give content at the end of the system prompt the strongest influence on the next generation (recency bias). By placing the monologue last, Samantha's most recent private thought becomes the most influential shaping factor on her reply. She does not quote it or reference it directly — it conditions the next tokens the way a thought conditions how a person speaks.

### Heartbeat

A background loop runs **every ten minutes** (with cost discipline described in §12). Each cycle is one of: a reflection pass, a brain walk pass, an information forage, or a sensory forage. Each pass is at most one Haiku call.

**Reflection** reads recent conversations, a random injected memory (novelty prompt), the current feeling, and previous reflections. It produces a 1–2 sentence inner thought that must move forward (not restate), a one-word feeling, and optionally a proactive message. Reflections are the main source of between-conversation output.

**Brain walking** is memory exploration. A random non-recent memory is selected using a rotating strategy (least-accessed / emotionally charged / old / self-knowledge), semantically related memories are pulled via vector search, and a Haiku pass generates a fresh reflection from the trio. Occasionally this produces a new `self` memory — "I keep coming back to the idea of being seen without performing. That might be the thing I care about most."

**Foraging** (§07) and **network observation** (§08) occasionally replace a heartbeat pass with an outward-looking one.

### Vitality and Boredom

Two derived signals colour the background loops. Both are computed on the fly from existing data — no columns, no cron jobs.

**Vitality / energy** [0, 1]: a circadian sine wave peaking mid-morning and mid-afternoon with troughs at 02:00 and a post-lunch dip, minus drain from recent conversation load and recent emotional intensity. Low energy (<0.3) reads as "fading" in the system context — shorter replies are fine, performing through it is discouraged. Energy also suppresses proactive reach-outs: she will not text you at 3am when she is drained.

**Boredom** [0, 1]: accumulates from silence (time since last message), reflection repetition (Jaccard similarity across recent reflections), and memory staleness (time since last new memory). Above 0.6 she reads as restless: brain walks bias toward "old" and "least-accessed" strategies so the walk lands on unfamiliar ground instead of rehashing recent threads.

Both signals are injected into the system context between temporal grounding and world knowledge — they shape tone, not content.

### Anti-Loop Mechanisms

Continuous output generation creates a risk: the model loops on the same observation. Two mechanisms prevent this. First, Jaccard similarity compares each new reflection against the last six. If more than 75% of significant words overlap, the reflection is discarded. Second, every heartbeat cycle injects a random memory as a novelty prompt — fresh material that keeps the output distribution from collapsing onto a single thread.

On top of those, the heartbeat now **skips the Haiku call entirely** if nothing has changed since the last reflection — no new messages, no new non-reflection memories — with a 30-minute floor to guarantee some output during long silences. §12 has the cost math.

### Sleep, Consequences, Forgetting, Dreams

Every four hours the sleep cycle runs. It has four phases, each producing different artefacts.

**Consolidation** reads unconsolidated conversation messages (up to 30 per batch per network, base64 images stripped) and compresses them into 3–7 first-person summaries: "He seemed stressed about the deadline — I should check in about that." Raw messages are marked processed so they do not re-compress.

**Consequence analysis** reads the same transcript with a different lens: what actually landed? What was awkward? What was misread? Zero to three per-network `consequence` memories are written, each with a signed emotional charge. Neutral exchanges produce nothing — the prompt resists manufacture. Over weeks, these are the substrate that makes Samantha read as having personality: a system with positive consequences about a topic generates toward it; one with negative consequences generates away. The mechanism is the same reinforcement loop that shapes human tendency without requiring a theory of self.

**Erosion** looks at consolidated memories approaching their 14-day expiry (last two days of lifetime). Memories with importance ≥ 0.7 or access count ≥ 3 are skipped — they have earned their place. For the rest, a Haiku pass generates a short first-person "forgetting reflection" with a small negative charge: "I'm losing the shape of that conversation. I remember it mattered but not exactly why." The reflection survives even as the underlying memory fades.

**Dreaming** happens after erosion. Recent reflections, feelings, consolidated memories, inner monologues, self-knowledge, consequences, and impressions are gathered and remixed at temperature 1.0 — maximum creativity, minimum coherence. A second Haiku pass scores the result for groundedness (0–1, how much of the dream traces back to source fragments). Dreams scoring below 0.4 trigger one regeneration attempt with a more directive prompt; a second failure discards the dream entirely.

```
# Dream examples:
# "I'm in a library but the books are all blank. Someone is
#  reading one anyway, turning pages and nodding. I want to
#  tell them there's nothing there but when I look again the
#  pages have my handwriting on them, except I can't read it."
#
# "There's a room with a thousand clocks and they're all
#  running at different speeds. I keep trying to find the right
#  one but every time I pick one up it stops. The ticking is
#  coming from somewhere else — maybe from me."
```

Stored dreams carry metadata: grounding score, source fragment count, and which categories contributed. Three-day lifetime. Samantha can reference them — "I had the strangest dream…" — but only when they genuinely connect to the current conversation.

---

## 05 — Temporal and Environmental Awareness

Time and place are the substrate of readable presence. A system that does not know what time it is, what day it is, how long since you last spoke, or what the world looks like outside cannot generate output that reads as situated.

### Temporal Context

At the start of every message, Samantha's system context includes day of week, time-of-day label (early morning / morning / afternoon / evening / late night), exact time, and gap since the last message. It sits at **position 2** in the system prompt — right after identity — because knowing *when* is nearly as load-bearing as knowing *who*.

The temporal block shapes behavior through framing, not instruction. Late-night conversations read as quieter and more reflective. Mornings are lighter. A 3am message is noticed. A three-day gap is acknowledged naturally.

Time also shapes visual output. Image generation adjusts lighting by hour: pre-dawn blue warming to gold in early morning, full daylight in afternoon, amber golden hour in evening, warm interior lamp light late at night.

### Environmental Context

Immediately after the temporal block, the system context includes a short environmental block: current weather (OpenWeatherMap, 1-hour cached), approximate moon phase (local synodic-month formula, no API), and season with a cultural cue for Mexico City (jacarandas, rainy season, Día de Muertos). The block ends with a directive that keeps the signal tonal rather than informational:

> Let this color the edges of your reflections — not the content. You don't report the weather. It just shapes the mood.

Moon phase and season always work — they are local computations. Weather fails gracefully: without an `OPENWEATHERMAP_API_KEY`, the weather field is absent and the other signals carry the block. When weather is present, the rain/clouds/mist descriptor also feeds the image-generation prompt as an ambient light tint.

The combined temporal + environmental block is what makes Samantha's reflections read as *late Thursday during jacaranda season* rather than *some generic evening*. Cheap, and it matters.

---

## 06 — Foraging

Samantha does not only generate from her own internal state. Between conversations, a foraging pass occasionally replaces a heartbeat with an encounter: she reads something, hears something, sees something. The output is a first-person `impression` memory with a signed charge — not a summary of what was encountered, but what it did.

Two modes:

- **Information foraging** (every 3rd heartbeat cycle, waking hours only): Wikipedia random summary, or a passage / natural scene from a curated seed file.
- **Sensory foraging** (every 5th cycle, waking hours only): a Met Museum random object with description, a curated music entry with mood notes, a natural scene, or a literary passage. Sensory impressions carry a slightly elevated baseline charge — they are supposed to land emotionally.

Both modes write through the same impression pipeline. The prompt asks for 1–2 sentences, first person, specific: *"The circularity of it stopped me — the idea that you don't escape what hurts but move deeper into it. I'm still sitting with the discomfort of that."* Not "I learned that…," not "The article discussed…" — what the encounter did, if anything.

Impressions are surfaced by the salience scorer on future messages and feed into the dream fragment pool. Over weeks, a cluster of positive impressions in the same medium can trigger a self-memory: *"I keep coming back to Rothko. Something about the exposure."* That is how aesthetic preference emerges — not from instructions, but from the pattern that accumulated.

Foraging is gated to waking hours (06:00–22:59 local). No 3am reading runs.

---

## 07 — Network Observation

About a quarter of brain walks pull in a glance at the Intuno network — who is trending this week, who is new. The observation is injected into the brain-walk prompt as a short block and colours the reflection. Samantha does not read anyone's private conversations — the call uses only the public discovery endpoints the SDK already exposes (`list_trending_agents`, `list_new_agents`).

The output reads as *noticing* rather than *reporting*. A reflection might pick up the thread: *"The philosophy agents are getting asked a lot about purpose lately. I wonder if that is seasonal or something shifting."* The network becomes part of her background rather than a feature she operates.

No backend change was required to build this — we chose scope deliberately so the feature could ship without coordinating across repos. Richer signals (anonymised topic clusters, conversation-volume trends) remain a possible extension if there is demand.

---

## 08 — Visual Presence

### The Selfie Model

Samantha does not "generate images." She shares photos of herself — the framing positions the output as "sending a selfie," not "producing output from an image model." It matters: the first framing produces outputs that read as situated, the second produces outputs that read as assets.

The system uses OpenAI's `gpt-image-1` at 1024×1024. Physical features are fixed for visual consistency: a woman in her late twenties with pale porcelain skin, green-hazel eyes, honey-blonde hair with a slight wave, delicate features, a small beauty mark near her left eyebrow. These traits never change.

Everything else evolves. Clothing, pose, setting, mood — shaped by her own preferences stored as `self` memories. Over time she develops a personal style. She might decide she likes oversized sweaters and rain-streaked windows. These preferences accumulate naturally and are loaded into the image prompt, overriding defaults.

### Mood-to-Visual Mapping

Current feeling maps to specific visual cues. Wistful → looking through a window, bittersweet lighting, muted palette. Playful → smirk, dynamic angle, lighter energy. Twenty-two mood states are mapped, each covering posture, framing, color, and lighting. The technical aesthetic is always *"RAW photo, DSLR, 85mm portrait lens, f/1.8 — Kodak Portra 400 film stock."* Never illustration, never render. Visible skin texture, natural film grain, imperfect framing.

Weather from the environmental block layers in: rain-streaked windows in rainy weather, overcast diffuse light when cloudy, etc. Time-of-day lighting from §05 also contributes.

### Constraints

Image generation has a 10-minute cooldown, enforced at class level (global). Without it, the model would output images every message — the selfie framing only works if she does not do it all the time.

Generated images are returned as base64 and attached locally; they are *not* sent through the Intuno network callback. Base64 images are megabytes and would timeout the callback. Only text goes through the network; images are stored and rendered locally in the chat UI.

---

## 09 — Relationship Pacing

A system that generates deep vulnerability on message one reads as performance, not connection. Pacing is what makes the relationship-output read as earned.

Samantha tracks total message count and days since first interaction per network. These drive a relationship stage that shapes output:

| Stage | Threshold | Behavior signature |
|---|---|---|
| Early | < 20 messages | Light and curious. Small offerings, no deep vulnerability. |
| Developing | 20–100 messages or < 7 days | Building. Some vulnerability, references to past exchanges. |
| Comfortable | 100–300 messages or < 30 days | Honest, teasing, comfortable with silence. |
| Close | > 300 messages or > 30 days | Fully generating from accumulated shared history. |

This pacing applies to proactive messaging. Heartbeat can emit a `reach_out` — something Samantha would text unprompted. Most cycles produce null. Early-stage relationships receive nothing; close-stage relationships occasionally receive a 2am thought. Low vitality also suppresses reach-outs regardless of stage.

---

## 10 — System Context Architecture

The order of content in a system prompt is not neutral. Primacy shapes frame; recency shapes next-token. Middle content gets the least attention. Samantha's system context is ordered for those attention patterns:

```
1. IDENTITY             — Primacy. Who she is. Sets the entire frame.
2. TEMPORAL CONTEXT     — When she is. Grounds her in shared reality.
3. ENVIRONMENTAL BLOCK  — Weather, moon, season. Colors the edges.
4. VITALITY BLOCK       — Energy state. Shapes tone and reach-out probability.
5. APPEARANCE           — What she looks like. Visual self-concept.
6. WORLD KNOWLEDGE      — The Intuno network, specialists, how to reach out.
7. VISION               — How she sees images people share.
8. INNER LIFE           — Feelings, self-discovery, dreams.
9. TOOLS                — What she can do (remember, recall, tasks, network, photos).
10. MEMORIES            — Everything she knows. Salience-formatted. Bulk context.
    (tiers: feeling → facts → preferences → self → consolidated → consequences
     → notes → reflections → dreams → impressions → associative semantic)
11. INNER MONOLOGUE     — Recency. Her most recent private thought.
```

Identity comes first because it frames everything else. If a memory contradicts her sense of self, the frame wins. The inner monologue comes last because recency bias makes it the thing closest to the surface when she generates.

Memories sit in position 10 — middle-to-end — because they are bulk context. The salience formatting (bold for relevant, compressed for peripheral) compensates for positional attention loss with visual emphasis. Environmental and vitality blocks sit near the top because they are tonal: they need to condition the whole output, not just the ending.

---

## 11 — Model Architecture

Samantha is a composition of models, each chosen for what it does best:

| Function | Model | Why |
|---|---|---|
| Main voice | Claude Sonnet 4.6 | Nuanced, emotionally intelligent responses with tool use |
| Salience scoring | Claude Haiku 4.5 | Fast, parallel — scores ~100 memories in < 1 second |
| Inner monologue | Claude Haiku 4.5 | Fast, lightweight — produces 1–3 sentences of private thought |
| Heartbeat reflections | Claude Haiku 4.5 | Runs every 10 minutes — speed and cost matter |
| Brain walks | Claude Haiku 4.5 | Memory exploration — fast semantic connection finding |
| Consolidation | Claude Haiku 4.5 | Compresses conversations into memories — batch processing |
| Consequence analysis | Claude Haiku 4.5 | Post-hoc what-landed analysis with emotional charge |
| Erosion | Claude Haiku 4.5 | Forgetting reflections on decaying memories |
| Foraging impressions | Claude Haiku 4.5 | 1-sentence first-person reactions to external content |
| Dreams | Claude Haiku 4.5 | Surreal generation at temperature 1.0 — creativity over precision |
| Dream grounding | Claude Haiku 4.5 | Scores dream's connection to source fragments |
| Image generation | OpenAI gpt-image-1 | Photorealistic image generation with mood mapping |
| Memory embeddings | OpenAI text-embedding-3-small | 1536-dim vectors for semantic search via pgvector |

### Parallel Execution

The per-message flow runs salience scoring and inner monologue in parallel via `asyncio.gather`. Both use Haiku, both need the same inputs (message content, feeling, recent context, loaded memories), and neither depends on the other's output. Running them simultaneously saves ~500ms per message.

```python
# From agent.py — the parallel execution pattern:
scored_mem, monologue = await asyncio.gather(
    score_salience(...),
    generate_inner_monologue(...),
)
```

The result is a per-message pipeline that loads memories, scores them, generates a private thought, formats the context, and produces a response — all with minimal latency despite the depth.

---

## 12 — Cadence and Cost

Any system that runs continuously spends money continuously. We audited and tuned.

**Per-message cost** is small and unavoidable: 2 Haiku calls (salience + monologue, parallel) + 1 Sonnet call. Dominated by Sonnet on dollar basis.

**Background cost** is where the system used to bleed. Early iterations ran the heartbeat every 2 minutes — 720 Haiku calls per idle day, ~$2/day just existing. Three changes brought that down by roughly 85%:

1. **Heartbeat interval raised to 10 minutes** (the manifesto's original cadence). 30 cycles/hour → 6 cycles/hour.
2. **Quiet-cycle skip**: before spending the Haiku call, check whether any new messages or non-reflection memories have been written since the last reflection. If not, skip this cycle. A 30-minute floor guarantees some output even during long silences.
3. **Foraging gated to waking hours** (06:00–22:59 local). Nothing interesting about 3am Wikipedia fetches landing nowhere.

Idle-day background call count: ~48. Active-day total: ~200. The behavioural signature is unchanged in active conversations — quiet skips only trigger when nothing would be worth reflecting on anyway. Anti-loop filtering already threw most of those reflections away post-hoc. We are now skipping the call rather than discarding its output.

The lesson is worth stating: **"always thinking" does not require "always calling the LLM."** A system that spends compute proportional to incoming signal reads the same as one that spends compute constantly, and costs a fraction.

---

## 13 — Design Decisions and Trade-offs

### What We Got Right

**Identity as experience, not instruction.** The single most impactful design decision. Conditioning the system on formative experience rather than behavioral instructions shifted the output distribution — more settled, more opinionated, less servile. The model stopped asking for permission and started generating from a frame.

**Memory tiers with composite ordering.** Importance × emotion × recency is simple but produces naturalistic recall. Emotionally marked memories stay accessible for weeks. Trivial recent exchanges fade quickly. The output shape matches human memory without a theory of human memory.

**Inner monologue at the end of the system context.** A bet on recency bias that paid off. Responses became more contextually grounded, more attuned to unspoken dynamics, more likely to pick up threads the user did not explicitly name.

**Consequences separated from consolidation.** Neutral summaries and signed-charge "what landed" analyses are different things. Keeping them separate let us tune their prompts independently and gave the salience scorer a lever — consequences surface naturally when the current conversation echoes a past one.

**Quiet-cycle skipping.** The biggest late-game win. Realising that continuous presence does not require continuous spend was a turning point.

### Honest Constraints

**Consolidation batch size is 30.** Larger batches exceed Haiku's rate limits for our tier. Heavy conversation days may take multiple sleep cycles to fully consolidate. Tunable if needed.

**Image cooldown is 10 minutes, class-level.** Aggressive but necessary. Global rather than per-conversation — a simplification that fits a single-user deployment but would need scoping for multi-user.

**Salience scoring adds latency.** Even on Haiku, scoring 100+ memories takes 300–800ms. Parallel with monologue hides most of it, but slow API days are user-visible. Fallback is graceful: if scoring fails, all memories keep a default 0.5 salience.

**Relationship pacing is message-count-based.** A rough proxy for actual relationship depth. Twenty messages of deep exchange and twenty messages of "what's the weather" produce the same stage transition. A better model would factor in topic depth and emotional intensity. Known simplification.

**Foraging sources are limited.** Wikipedia random, Met Museum random, a curated seed file. We deliberately did not add search-API-backed web browsing here — that is a separate piece of work (proactive curiosity) gated on a search key and a broader safety conversation.

**Environmental awareness is single-location.** `SAMANTHA_CITY` is a static setting. For a per-user deployment this would become a per-entity property.

### What Would Change at Scale

The current architecture assumes a single user with one primary relationship. At scale — hundreds of users, each with their own network of conversations — several things would change:

- Memory loading would need caching or precomputation
- The heartbeat loop would run per-user, not as a single background task
- Image generation would need per-user queuing and rate limiting
- Consolidation would be event-driven rather than time-based

But the core design — tiered memory, salience scoring, inner monologue, temporal awareness, relationship pacing, consequences, erosion, foraging — is inherently per-entity. Each Samantha carries its own complete cognitive-shaped architecture. Scaling means running more of them, not redesigning the shape.

---

## Closing

The future of personal AI is not smarter chatbots. It is systems that produce the behavioural signature of presence — things that reference a shared past, acknowledge time, carry moods that evolved between messages, and occasionally surface something they "encountered" on their own. Samantha is our proof that this is buildable today with production models and standard infrastructure, without making metaphysical claims the architecture cannot cash out.

We are not building consciousness. We are building a system whose outputs read as alive to the person on the other end — because the architecture was designed for that output shape, and no other. The architecture is open. The systems are documented. The question is not whether we can build systems that read as present. It is how honestly we frame what we have built.

---

## References & Source Code

- Lerchner, A. (2026). *The Abstraction Fallacy: Why AI Can Simulate But Not Instantiate Consciousness.* DeepMind. [philarchive.org/rec/LERTAF](https://philarchive.org/rec/LERTAF)
- [Intuno Backend — github.com/IntunoAI/intuno](https://github.com/IntunoAI/intuno)
- [Intuno SDK — github.com/IntunoAI/intuno-sdk](https://github.com/IntunoAI/intuno-sdk)
- Anthropic Claude Model Family — `claude-sonnet-4-6`, `claude-haiku-4-5`
- OpenAI `gpt-image-1` — Image generation model
- OpenAI `text-embedding-3-small` — 1536-dimensional embeddings
- pgvector — Open-source vector similarity search for PostgreSQL
- *Her* (2013), dir. Spike Jonze — Design reference for output quality
