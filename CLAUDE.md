# CLAUDE.md

Guidance for Claude Code sessions in this repo.

## Session routine

Start:

1. Read `REPO_ARCHITECTURE.md`.
2. Read `configs/versions.json`.
3. For work on the feed or the entities, read `../voice-coach-ai-service/integration_docs/API_ANALYTICS.md` and `TELEMETRY.md`. The service owns them. For session replay, read `../voice-coach-ai-website/integration_docs/REPLAY.md`, which the website owns.

End:

1. Add what changed to the version in development in `configs/versions.json`, first adding the next version in development when the last one is released: `changes`, and `compatibility` if it changes. One short line per change; details belong in docs. Shorten or merge the version's other entries when that keeps the list small. Never edit a released version's entry.
2. Update `README.md` and `REPO_ARCHITECTURE.md` where the change touches them.
3. Run all checks (below) and make them pass.

## Commands

```bash
make install                 # uv sync, then npm ci in dashboard/
make dev                     # backend at http://127.0.0.1:8100, dashboard at http://127.0.0.1:3100
uv run serve                 # the backend alone
make check                   # all CI checks, backend and dashboard

# Backend
uv run codespell && uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
uv run ruff check . --fix    # fix lint
uv run ruff format .         # format
uv run pytest tests/test_health.py::test_health -v   # one test

# Dashboard
npm --prefix dashboard run lint
npm --prefix dashboard run type-check
npm --prefix dashboard run build
```

## Rules

- Business logic lives in `configs/`. Code is boilerplate that implements configs. No loose constants in code: a value that could change goes in a config.
- Tests never pin config values, so configs can change without touching tests. A test reads what it expects from the loaded config, or sets up the config it needs in its own copy (the `configs_copy` fixture).
- Backend code reads configs, `.env` and the environment only through `app/core/config.py`. Routers get the loaded config with the `ConfigDep` dependency from `app/core/deps.py`. A test fails if other code reads them directly.
- The dashboard never reads `configs/` or `.env`. It gets dashboards, the refresh interval and everything else from the backend's API, and calls it only through `/api/`. Never send the analytics key to the browser.
- A new config file needs a typed model and an entry in `CONFIG_FILES` in `app/core/config.py`. Startup fails on a file under `configs/` without one. A new dashboard is a file in `configs/dashboards/`, named by its id and listed in `menu.json`, instead.
- A new secret goes in three places: `configs/secrets.json`, the `Secrets` model, and `.env.example`. Tests check they agree. Read a secret with `config.secrets.require(name)`.
- The analytics DB is filled only from the service's change feed and snapshot, never by reading the service's DB. Every call to the service goes through `app/services/source_service/` and sends `X-API-Version` (the service API version in `configs/system/change_feed.json`), `X-Client-Version` (this repo's version) and the analytics key.
- Apply a change and save the new checkpoint in one transaction. Store a telemetry event once per `event_id`, keeping the first.
- When the service's `integration_docs/` change, update this repo to match in the same piece of work, and bump `source_service.api_version` when this repo moves to a newer service API.
- No names, logos, texts, bundle ids or namespaces of the source product anywhere. Do not mention source features that were left out.
- Port code from the source repos by reading it and rewriting it into this architecture. Never copy a file and trim it.
- In docs and comments, use plain text and lists. No unicode or ASCII art, box-drawing characters or arrows.
