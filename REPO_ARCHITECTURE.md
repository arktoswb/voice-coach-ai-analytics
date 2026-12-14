# REPO_ARCHITECTURE.md

Where files go in this repo, including folders that do not exist yet. Do not create empty folders. When a new file needs a home, find it here.

`CLAUDE.md` tells each session: read this file first, then `configs/versions.json`.

This repo is the analytics service. It has a backend with its own DB and a web dashboard. It never reads the service's DB: it reads the service's change feed and snapshot over HTTP, as `integration_docs/API_ANALYTICS.md` in the service repo describes, and keeps its own copy. The service owns `integration_docs/`; this repo reads them there and keeps no copy.

## Layout

- `README.md`. Concise. What is included, what is not, how the repo can be useful.
- `LICENSE`. MIT.
- `.github/workflows/ci.yml`. Backend: spellcheck, lint, format, type check, tests. Dashboard: lint, type check, build.
- `CLAUDE.md`. Commands, session start and end routine, rules.
- `REPO_ARCHITECTURE.md`. This file.
- `Makefile`. `make install`, `make dev`, `make check`, `make fix`. Each is a short list of the commands below, nothing more.
- `pyproject.toml`, `uv.lock`, `.python-version`. Backend dependencies and tool settings (ruff, mypy, pytest, codespell, alembic).
- `.env.example`. Every secret named in `configs/secrets.json`, empty. The real `.env` is never committed.
- `configs/`. JSON files that configure the project. All business logic lives here. No loose constants in code. A new feature that can use a config gets one. Every file has a typed model in `app/core/config.py`, which is the only code that reads them. The dashboard never reads them: it gets what it needs from the backend's API.
  - `versions.json`. Log of released versions and the version in development, with a description of changes and backwards compatibility rules for each. Sent to the service as `X-Client-Version`.
  - `secrets.json`. Describes each secret. Values live in `.env`.
  - `dashboards.json`. The menu: the dashboards in order, each with its views. A view has an id, title, description, type (timeseries, table or logs) and the entities it draws from. Later, each view's default filters, time windows and graphs.
  - `system/`
    - `server.json`. Backend host, port, log format, CORS.
    - `dashboard_server.json`. Host and port of the Next.js dashboard.
    - `database.json`. DB URL. A SQLite file in `data/`.
    - `change_feed.json`. The service this repo reads: its URL, the service API version this repo is built against, the version headers, the analytics key header and secret, the refresh interval, and how many changes or snapshot rows to ask for in one request (`page.limit`).
  - `historic.json`. Which daily snapshots to freeze and from which date.
- `data/`. Local SQLite DB file. Gitignored, created on first run.
- `app/`. Backend source code: boilerplate that implements the configs.
  - `main.py`. `create_app()` and the `serve` entry point (backend alone).
  - `dev.py`. The `dev` entry point: starts the backend and the dashboard on their configured ports, passes the backend URL to the dashboard as `BACKEND_URL`, stops both together.
  - `core/`. Config loader (`config.py`), shared dependencies (`deps.py`), error answers (`errors.py`), DB setup and migration runner (`database.py`).
  - `routers/`. Endpoints for the dashboard, one file per domain. Thin: parse, call a service, answer.
    - `health.py`, `status.py` (the service's reachability, key, feed checkpoint), `dashboards.py` (the dashboard list).
    - `analytics/`. One router per entity: table, logs, time series and metrics endpoints, built by one shared factory.
    - `schemas.py`. Request and response models shared by several routers. A model used by one router stays in its file.
  - `services/`. Business logic, one folder per domain.
    - `source_service/`. The HTTP client of the service (`client.py`): base URL, version headers, analytics key.
    - `change_feed/`. The reader loop that reads changes after the checkpoint, applies them and acknowledges them every refresh interval (`reader.py`), applying one change to the DB (`apply.py`), and rebuilding from the snapshot after a `410` or on a new DB (`rebuild.py`).
    - `historic/`. Daily snapshots, frozen once the day ends and never recomputed.
    - `metrics/`. Canonical metrics entries and the table, logs and time series transforms, rewritten for this repo from the reference code. One loader per entity turns DB rows into entries (`loaders/`).
  - `models/`. DB models, one file per domain. `__init__.py` imports them all, so the migrations see every table.
    - `feed_state.py`. The reader's checkpoint: the sequence of the last change applied.
    - The copies of the service's entities, one table each, keyed by `entity_id`, with the payload fields. Telemetry events, one row per `event_id`. Historic snapshots.
- `migrations/`. Alembic migrations, starting from one clean initial migration in `versions/`. The app runs them to the latest at startup. Write a new one with `uv run alembic revision --autogenerate -m "..."`, then read and tidy it.
- `tests/`. Backend unit and API tests (pytest), mirroring `app/`. The service is faked with an `httpx2.MockTransport`; tests never call a real service.
- `scripts/`
  - `user_data_migration/`. Rewrite stored data when the service's entities or telemetry change, matching the service's own migration scripts.
  - `reports/`.
- `dashboard/`. The Next.js web dashboard (App Router, TypeScript, Tailwind, Recharts). Its own `package.json`, `package-lock.json` and `.nvmrc`. It calls the backend through its `/api/` path, which `next.config.ts` rewrites to `BACKEND_URL`.
  - `src/app/`. Pages. `layout.tsx` puts the menu beside every page. `page.tsx` opens the first view of the first dashboard, `dashboards/[dashboard]/page.tsx` the first view of that dashboard. `dashboards/[dashboard]/[view]/page.tsx` shows one view.
  - `src/components/`. Shared components: the menu of dashboards and their views (`Menu.tsx`), and later the dashboard shell and its table, logs and time series views.
  - `src/lib/`. The backend client and its types (`api.ts`), hooks (`useBackend.ts`, `useDashboards.ts`).

## Logging

- Logs go to stderr, in the format from `configs/system/server.json`. A real project ships them to an error tracker such as Sentry.
- Pick each log level for its case:
  - A bug that someone must fix logs at ERROR, or raises. Example: a change the reader cannot apply.
  - An expected problem, such as the service being unreachable on one refresh, takes its level from the config of the feature that logs it.
  - Progress and diagnostics log at INFO or DEBUG.
- Any other level that someone may want to change also goes in a config under `configs/`.
