# Samantha Foundation

**An open-source framework for building AI entities that read as present.** Not a chatbot — a system whose outputs carry the behavioural signature of continuity: persistent memory that ages and consolidates, a private pre-response step, a heartbeat loop that runs between conversations, a sleep cycle that produces dream-like artefacts, temporal and environmental grounding, and a relationship model that paces output intimacy based on shared history.

This is the framework that powers [Samantha](./examples/samantha/) — the personal AI entity Intuno built as a reference implementation. The framework is generic. Samantha is one entity you can build with it. You can build your own.

> **Read the manifesto first:** [intuno.net/manifesto/samantha](https://intuno.net/manifesto/samantha) — it explains what this is, what it isn't (we're not claiming consciousness — see [Lerchner's *Abstraction Fallacy*](https://philarchive.org/rec/LERTAF)), and the design rationale behind every mechanism in this repo. Also mirrored locally at [docs/architecture.md](./docs/architecture.md).

## One-command quickstart

```bash
git clone <repo> samantha-foundation && cd samantha-foundation
cp .env.example .env          # fill in ANTHROPIC_API_KEY, OPENAI_API_KEY, INTUNO_API_KEY
docker compose up -d
open http://localhost:8001/chat
```

Your entity is configured via [`./entity/`](./entity/). The default config is a minimal placeholder; [`./examples/samantha/`](./examples/samantha/) is a full reference config you can study or copy.

## What you get

- **Tiered memory** (fact · preference · self · consolidated · consequence · reflection · dream · impression) with composite importance×emotion×recency ordering and pgvector semantic search
- **Background loops** — heartbeat (reflections, brain walks, foraging) and sleep cycle (consolidation, consequence analysis, erosion, dreams)
- **Vitality and boredom signals** derived from circadian rhythm + conversation load
- **Temporal + environmental awareness** — time-of-day, weather, moon phase, seasonal cultural cues
- **Network integration** — joins the [Intuno](https://intuno.ai) agent network so your entity can discover and talk to other agents
- **Photorealistic self-representation** (optional) — entities with appearance can share selfies with mood-mapped lighting
- **Cost discipline** — quiet-cycle skipping means ~$0.50–$1/day for an actively-used entity instead of ~$3–$4

## What you need

- Docker Desktop (or any compose-capable docker)
- An [Anthropic API key](https://console.anthropic.com/settings/keys)
- An [OpenAI API key](https://platform.openai.com/api-keys) (for embeddings + optional image generation)
- An [Intuno API key](https://intuno.ai) (free tier)

## Documentation

- [QUICKSTART.md](./QUICKSTART.md) — step-by-step first run
- [docs/architecture.md](./docs/architecture.md) — the design manifesto
- [docs/configuration.md](./docs/configuration.md) — every knob, with defaults
- [docs/intuno-setup.md](./docs/intuno-setup.md) — getting onto the network

## License

MIT. See [LICENSE](./LICENSE).
