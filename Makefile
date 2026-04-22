.PHONY: up down logs shell migrate psql backup fresh install dev test

# ── Docker Compose workflow (recommended) ────────────────────────

up:
	@test -f .env || (echo "No .env found. Run: cp .env.example .env && edit it" && exit 1)
	docker compose up -d

down:
	docker compose down

logs:
	docker compose logs -f foundation

shell:
	docker compose exec foundation /bin/bash

migrate:
	docker compose run --rm migrate

psql:
	docker compose exec db psql -U foundation -d foundation

backup:
	@mkdir -p backups
	docker compose exec -T db pg_dump -U foundation -d foundation -F c > "backups/foundation_$$(date +%Y-%m-%d_%H%M).dump"
	@ls -lh backups/*.dump | tail -1

fresh:
	docker compose down -v
	docker compose up -d

# ── Local dev (without Docker) ───────────────────────────────────

install:
	uv sync

dev:
	uv run uvicorn foundation.main:app --reload --host 0.0.0.0 --port 8001

test:
	uv run python -c "from foundation.main import app; print('imports OK')"
