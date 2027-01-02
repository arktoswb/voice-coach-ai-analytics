# Voice Coach AI analytics

An example of in-house analytics for any service with users and AI agents. A backend with its own DB reads the service's change feed, and a web dashboard shows users, telemetry and agent calls.

It is the analytics client of the [Voice Coach AI service](https://github.com/arktoswb/voice-coach-ai-service), a simplified example repo that runs on your own computer. Business logic lives in `configs/`, and [REPO_ARCHITECTURE.md](REPO_ARCHITECTURE.md) says where everything goes.

![Dashboards overview](screenshots/dashboards_overview_desktop.png)

## What is included

The change-feed ingest. Every refresh interval, or on `POST /feed/pull`, the backend reads the service's change feed: users, artifacts, the coach Session Log, feature requests, contact messages, agent calls and telemetry events, each with only the fields the views need. A new DB, or a reader that fell behind, rebuilds from the service's snapshot. Historic Data keeps anonymous counts per day, frozen once the day is over, so charts keep their past after users are deleted.

The dashboards, each defined in one file in `configs/dashboards/`:

- Feedback: feature requests and contact messages.
- Users: Historic Data, signups, active users, retention and activity by day and week, the users table, the telemetry table, and telemetry sessions as timelines, each with a Play button that replays it in the app.
- AI agent calls: agents performance (failures, slow calls, median and p95 latency, tokens), agent logs with each call's messages and system prompt, A/B logs with each control call next to its variant calls, and A/B results.

A view is time series graphs, a table or logs. A viewer filters, slices, groups, picks columns, edits graphs and lines, and downloads CSV. Everything a viewer changes lives in the URL, so a shared link shows the same view.

![Agents performance](screenshots/agents_performance_graphs_desktop.png)

![Users table](screenshots/users_table_desktop.png)

![Historic data](screenshots/historic_data_graphs_desktop.png)

<p>
  <img src="screenshots/agent_logs_mobile.png" alt="Agent logs" width="24%">
  <img src="screenshots/ab_agent_experiments_logs_mobile.png" alt="A/B agent logs" width="24%">
  <img src="screenshots/ab_agent_experiments_table_mobile.png" alt="A/B results" width="24%">
  <img src="screenshots/retention_graphs_mobile.png" alt="Retention" width="24%">
</p>

## What is not included

- Hosting.
- OAuth or any other login.
- Privacy controls. Everything about every user is visible here: names, messages, agent inputs and outputs, every telemetry event.

## Where it is most useful

Reviewing agents' work: every agent call with its input, system prompt, messages and output, next to the user who made it, its latency and tokens, and A/B experiments side by side.

For conventional user metrics, such as signups, retention and funnels, connect a third-party analytics service.

## Scale

Not expected to work well with large numbers. Each entity is loaded whole into memory and every request computes over it in Python. By the time the numbers grow, connect a third-party analytics service. The shared telemetry contract, one event format for the service and every client, defined in the service's `integration_docs/TELEMETRY.md`, is what makes that step easy: the same events go to the new service unchanged.

Tested on about 500 users and 100k telemetry events. The first activity view took about 4 seconds to load, then everything worked fast: any user metrics, and repeated calls.

## Why a separate repo and DB

- The service stays small. Its DB holds what the app needs; telemetry and Historic Data live only here.
- Analytics never slows the app down. Heavy reads hit this DB, not the service's.
- The service's schema can change freely. The change feed and the telemetry format in its `integration_docs/` are the only contract.
- History survives. Deleting a user or an artifact in the service removes them here too, but the frozen daily counts keep them.
- Analytics can be replaced. A third-party service can read the same feed and the same events, and the service does not change.
- Access is separate. Who may see everything about every user is decided here, apart from who may use the app.

## Run locally

Needs [uv](https://docs.astral.sh/uv/getting-started/installation/), which installs the right Python by itself, and Node.js 22 with npm.

```bash
make install     # install
make dev         # backend at http://127.0.0.1:8100, dashboard at http://127.0.0.1:3100
```

The first run creates the SQLite DB in `data/`, and every start migrates it to the latest schema.

To read the service, run it at the URL in `configs/system/change_feed.json`, and set the same `ANALYTICS_API_KEY` in this repo's `.env` (copy `.env.example`) and in the service's.

To replay sessions, also run `npm run tools` in the website repo, `voice-coach-ai-website`. Its replay page opens at the URL in `configs/system/replay.json`. A replay shows the user's artifacts and Session Log as they are now: the backend reads them from the service when you press Play and does not store them.

## License

MIT. See `LICENSE`.

The metrics core in `app/services/metrics/` is rewritten from `metrics_core` by Near AI, MIT licensed. Its notice is in `app/services/metrics/LICENSE`.
