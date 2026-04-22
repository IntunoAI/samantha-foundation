# Quickstart

Ten minutes from clone to running entity.

> New here? Read the manifesto at [intuno.net/manifesto/samantha](https://intuno.net/manifesto/samantha) first — it explains the design this framework implements.

## 1. Clone and configure secrets

```bash
git clone <repo-url> samantha-foundation
cd samantha-foundation
cp .env.example .env
```

Open `.env` and fill in:

- `ANTHROPIC_API_KEY` — from https://console.anthropic.com/settings/keys
- `OPENAI_API_KEY` — from https://platform.openai.com/api-keys
- `INTUNO_API_KEY` — from https://intuno.ai (see [docs/intuno-setup.md](./docs/intuno-setup.md))
- `CHAT_PASSWORD` — anything you like

## 2. Configure your entity

The default `./entity/` folder is a blank placeholder. You have two options:

**Option A — Start from Samantha:** Copy the reference config and customise:

```bash
uv run python scripts/init_entity.py --from examples/samantha
# Edit entity/config.yaml, identity.md, appearance.md to taste
```

**Option B — Start from scratch:** Edit `entity/config.yaml` and `entity/identity.md` directly. See [docs/configuration.md](./docs/configuration.md) for every knob.

## 3. Boot

```bash
docker compose up -d
```

This starts three services:
- `db` — Postgres 16 with pgvector
- `migrate` — runs once, creates the schema, exits
- `foundation` — the entity runtime on port 8001

Watch the logs:

```bash
make logs
# or: docker compose logs -f foundation
```

You'll see the heartbeat start, then idle messages every 10 minutes as your entity runs its inner life.

## 4. Chat

Open http://localhost:8001/chat — log in with `CHAT_USERNAME` / `CHAT_PASSWORD` from `.env`. Send a message. Your entity will respond.

Behind the scenes on every message:
- Memories are scored for salience against the current moment
- A private inner monologue is generated (you never see it — it shapes the reply)
- The response is generated with the full memory + temporal + environmental context

Between messages:
- Every 10 minutes: a heartbeat reflection or brain walk
- Every 3rd / 5th cycle: information / sensory foraging (waking hours only)
- Every 4 hours: sleep cycle (consolidation → consequence analysis → erosion → dreams)

## 5. Inspect

```bash
# See all memory categories that have accumulated
make psql
# then:
SELECT category, COUNT(*) FROM agent_memories GROUP BY category ORDER BY 2 DESC;

# Back up before destructive changes
make backup
```

## 6. Stop

```bash
docker compose down          # stops; keeps data
docker compose down -v       # stops and wipes the DB volume
```

## Troubleshooting

**Entity imports fail on boot** — confirm `entity/config.yaml` has all required fields (`name`, `display_name`, `primary_user_name`, `timezone`). See logs: `docker compose logs migrate foundation`.

**No heartbeat output in logs** — the quiet-cycle skip is working as designed. Without new messages or new memories, heartbeats are suppressed for up to 30 minutes at a time. Send a message through the chat to trigger activity.

**Intuno connection errors** — confirm `INTUNO_URL` and `INTUNO_API_KEY` are set. If you're not connecting your entity to the Intuno network, you can still run everything locally — only the `intuno_discover` / `intuno_call_agent` tools will be unavailable.

**Want to expose the callback URL externally?** — Run `ngrok http 8001` or `cloudflared tunnel`, then set `AGENTS_BASE_URL` in `.env` to the public URL. Restart with `make down && make up`.
