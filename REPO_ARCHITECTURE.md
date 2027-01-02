# REPO_ARCHITECTURE.md

Where files go in this repo, including folders that do not exist yet. Do not create empty folders. When a new file needs a home, find it here.

`CLAUDE.md` tells each session: read this file first, then `configs/versions.json`.

This repo is the analytics service. It has a backend with its own DB and a web dashboard. It never reads the service's DB: it reads the service's change feed and snapshot over HTTP, as `integration_docs/API_ANALYTICS.md` in the service repo describes, and keeps the analytics data its dashboard views use. It does not mirror the service's entities: it stores only the fields the views use, and the metrics loaders shape them for each view when it is queried. The service owns `integration_docs/`; this repo reads them there and keeps no copy.

## Layout

- `README.md`. Concise. What is included, what is not, how the repo can be useful.
- `screenshots/`. Dashboard screenshots the README shows, named by view and `_desktop` or `_mobile`.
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
  - `dashboards/`. The dashboards, one file each.
    - `menu.json`. The menu: the dashboards in order, by id.
    - `<id>.json`, such as `feedback.json`, `users.json` and `agent-calls.json`. One dashboard: its id, which is its file name, title, description and views. Startup fails on a file the menu does not list. A view has an id, title, description, type (timeseries, table or logs), the metrics entity it reads and its default filters. A table adds slices, columns and sorting; logs add groups and columns, newest first, and may show each group as a timeline (header fields, path fields, inline field prefixes, and the group a play button replays), such as telemetry sessions; a timeseries view adds how many days back and its graphs, each with a granularity (day or week) and lines. A line may have parameters: values of a metric a viewer may change, such as a latency threshold, used in the line's conditions on that metric as `{id}`. A share or retention line may set `min_denominator`. These are defaults: a viewer may change every graph and line on the dashboard.
  - `metrics.json`. The metrics entities: by entity, its time field, its distinct field (such as users), its detail fields, and where its time series end: now, or at its last entry for data that comes later, such as Historic Data. The description and unit of each entity's fields, where its entries hold a conversation, such as an agent call's system prompt and messages, and the description of the fields every summary has. Rounding, the most megabytes the kept answers may take, the logs page size, time series buckets (origin, the most buckets, slices) and how the telemetry and agent call loaders shape fields.
  - `system/`
    - `server.json`. Backend host, port, log format, CORS.
    - `dashboard_server.json`. Host and port of the Next.js dashboard, and how often it reads `GET /feed`.
    - `database.json`. DB URL. A SQLite file in `data/`.
    - `change_feed.json`. The service this repo reads: its URL and feed paths, the service API version this repo is built against, the version headers, the analytics key header and secret, the error codes that start a rebuild, the refresh interval, whether the timer pulls, the log level of a failed pull, and how many changes or snapshot rows to ask for in one request (`page.limit`). Also the service's paths for the content a replay shows.
    - `replay.json`. Session replay: the URL of the website's replay page, and the log level when the service does not give some of its content.
  - `entities.json`. The names here of entities the feed names otherwise. Opt-in: by entity, the payload fields this repo stores, each used by a view; any other field is skipped. Also the entity of the service's users, and what happens to the rows that name a user when the user is deleted: removed, or kept without the user, as the service does.
  - `historic.json`. Historic Data: the date the daily counts start, the fields that may be grouped by (opt-in, never one that identifies a person), and each metric: its entity, time field, kind of count (total, in the day, distinct values in the day) and optional group.
- `data/`. Local SQLite DB file, in WAL mode so a reader keeps one snapshot without blocking the feed's writes. Gitignored, created on first run.
- `app/`. Backend source code: boilerplate that implements the configs.
  - `main.py`. `create_app()` and the `serve` entry point (backend alone).
  - `dev.py`. The `dev` entry point: starts the backend and the dashboard on their configured ports, passes the backend URL to the dashboard as `BACKEND_URL`, stops both together.
  - `core/`. Config loader (`config.py`), shared dependencies (`deps.py`), error answers (`errors.py`), DB setup and migration runner (`database.py`).
  - `routers/`. Endpoints for the dashboard, one file per domain. Thin: parse, call a service, answer.
    - `health.py`, `status.py` (the service's reachability, key, feed checkpoint, last pull and its error), `feed.py` (`POST /feed/pull`: pull now; `GET /feed`: the last pull and a data version that changes with the data), `dashboards.py` (the dashboard list, and the series of a timeseries view, streamed as NDJSON line by line, for its configured graphs or a viewer's). The backend keeps no viewer state: the dashboard keeps it in the URL.
    - `replay.py`. Session replay: a session's stored records, and the data the replay page asks for.
    - `analytics/`. One router per metrics entity under `/analytics/<entity>/`: table, table CSV, schema (fields with their descriptions and units, and where entries hold a conversation), slices (the fields the filtered entries can be sliced by, for a viewer to pick from: a metadata field by value or by a condition, a number field by a condition such as a range, with its min and max), logs, logs CSV, log entry and time series, built by `make_router` in `factory.py`.
    - `schemas.py`. Request and response models shared by several routers. A model used by one router stays in its file.
  - `services/`. Business logic, one folder per domain.
    - `source_service/`. The HTTP client of the service (`client.py`): base URL, version headers, analytics key, the feed, acknowledge and snapshot calls, the content a replay shows, and their answers. The only code that calls the service. It never writes the service's data.
    - `change_feed/`. The reader (`reader.py`): one pull at a time, from the timer every refresh interval or from `POST /feed/pull`. It reads the changes after the checkpoint, applies them and saves the new checkpoint in one transaction, acknowledges them, and stores the time of the pull. Applying one change or snapshot row, idempotently, with the user delete rules (`apply.py`). Rebuilding from the snapshot in one transaction on a new DB or after a `410` or `409` (`rebuild.py`). The tables of the entities and the check of the entities config (`entities.py`).
    - `replay/`. What a session replay is given (`session.py`), as `integration_docs/REPLAY.md` in the website repo describes: records and users from this DB, artifacts, Session Log entries, images and content from the service on demand, never stored. What the service does not give is left out.
    - `historic/`. Historic Data (`freeze.py`): after each pull, anonymous counts per day for each metric of the historic config, frozen once the day ends and never recomputed, so they survive deletions.
    - `metrics/`. Entries (`entry.py`), conditions for filters and slices (`conditions.py`), grouping and summaries (`aggregate.py`), and the table, logs and time series built from them (`table.py`, `logs.py`, `timeseries.py`), rewritten from Near AI's `metrics_core` under its MIT notice (`LICENSE`). One loader per entity turns DB rows into entries (`loaders/`). The store moves an entity's detail fields to details after its loader, so they work alike for every entity and field, and keeps each entity's entries whole, and answers up to a size measured as their JSON, least recently used dropped first, in memory until a pull changes the data (`store.py`). The answers the routers give (`views.py`). Built for small data, as `__init__.py` says.
  - `models/`. DB models, one file per domain. `__init__.py` imports them all, so the migrations see every table.
    - `feed_state.py`. The reader's checkpoint: the sequence of the last change applied, the last rebuild's `snapshot_through`, and the times of the last rebuild and the last pull.
    - `user.py`, `artifact.py`, `coach_session_log.py`, `feedback.py` (feature requests, contact messages), `agent_call.py`. The analytics data of the feed's entities, one table each named as the entity here: the feed's name, unless `feed_names` in `configs/entities.json` gives another, as for `coach_session_logs` (the feed's `session_logs`), keyed by `entity_id`, with the fields `stored` in `configs/entities.json` lists as columns. To keep a new field, list it, add its column in a migration, and rebuild from the snapshot.
    - `telemetry_event.py`. Telemetry events, one row per `event_id`. Kept only here.
    - `historic.py`. Historic Data: the frozen days and their counts per metric and group.
- `migrations/`. Alembic migrations, starting from one clean initial migration in `versions/`. The app runs them to the latest at startup. Write a new one with `uv run alembic revision --autogenerate -m "..."`, then read and tidy it.
- `tests/`. Backend unit and API tests (pytest), mirroring `app/`. The service is faked with an `httpx2.MockTransport`; tests never call a real service. `services/fake_feed.py` fakes the service's change feed and snapshot.
- `scripts/`
  - `user_data_migration/`. Rewrite stored data when the service's entities or telemetry change, matching the service's own migration scripts.
  - `reports/`.
- `dashboard/`. The Next.js web dashboard (App Router, TypeScript, Tailwind, Recharts). Its own `package.json`, `package-lock.json` and `.nvmrc`. It calls the backend through its `/api/` path, which `next.config.ts` rewrites to `BACKEND_URL`.
  - `src/app/`. Pages. `layout.tsx` wraps every page in the shared providers. `page.tsx` lists the dashboards and their views. `dashboards/[dashboard]/page.tsx` opens the first view of that dashboard. `dashboards/[dashboard]/[view]/page.tsx` shows one view by its type. A viewer's choices in a view, such as filters, slices, groups, columns, sorting, days and changed or new graphs, live in the URL's query, so a refresh, the back button and a pasted link show the same view, and Reset view drops the query. Absent parameters take the view's defaults from `GET /dashboards`. The last query of each view is also kept in the browser's local storage, so the menu opens a view as it was left.
  - `src/components/`. The page frame, the control panel on the left with the menu and the view's controls, and the title bar with the data's freshness and the refresh button (`Frame.tsx`, `Menu.tsx`, `Panel.tsx`, `Dialog.tsx`, `RefreshStatus.tsx`, `ResetButton.tsx`, `DashboardList.tsx`, `OpenFirstView.tsx`, `Providers.tsx`). One folder per view type: `timeseries/` (the view, a graph card, the graph editor), `table/` (the view, and the column selection tree), `logs/` (entries, groups, and groups as timelines in `SessionTimeline.tsx`).
  - `src/lib/`. The backend client and its types (`api.ts`), an entry's conversation (`conversation.ts`), the window messages that pass a session to the website's replay page (`replay.ts`), the backend's graph rules (`graphRules.ts`), a view's state in the URL (`viewState.ts`, `useViewQuery.ts`), the streamed series (`useSeriesStream.ts`), the data's freshness (`useFeed.tsx`), the dashboards list (`useDashboards.tsx`), other hooks (`useBackend.ts`, `usePost.ts`), series colors (`colors.ts`, the validated palette of the dataviz method) and value formats (`format.ts`).

## Logging

- Logs go to stderr, in the format from `configs/system/server.json`. A real project ships them to an error tracker such as Sentry.
- Pick each log level for its case:
  - A bug that someone must fix logs at ERROR, or raises. Example: a change the reader cannot apply.
  - An expected problem, such as the service being unreachable on one refresh, takes its level from the config of the feature that logs it.
  - Progress and diagnostics log at INFO or DEBUG.
- Any other level that someone may want to change also goes in a config under `configs/`.
