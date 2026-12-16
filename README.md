# Voice Coach AI analytics

Analytics for the Voice Coach AI service: a backend with its own DB that reads the service's change feed, and a web dashboard.

Work in progress. Today it has:

- The feed reader. Every refresh interval, or on `POST /feed/pull`, the backend reads the service's change feed into the analytics data its dashboard views use: users, artifacts, the coach Session Log, feature requests, contact messages, agent calls and telemetry events, each with only the fields the views need, and acknowledges the changes. A new DB, or a reader that fell behind, rebuilds from the service's snapshot. Deleting a user here removes their rows, as the service does.
- Historic Data: anonymous counts per day, frozen once the day is over, so charts keep their past after deletions.
- `GET /status`: the service's reachability, the feed checkpoint and the last pull. `GET /feed`: how fresh the data is, cheaply, for the dashboard.
- Metrics endpoints for each entity (users, telemetry events, agent calls, feature requests, contact messages, Historic Data) under `/analytics/<entity>/`: a table sliced into rows, the same table as CSV, the entity's fields, the fields a viewer can slice the filtered entries by, logs one by one or grouped, the logs as CSV, one log entry with its details, and time series by day or week.
- Dashboards defined in `configs/dashboards/`, one file each, in the order of `menu.json`. Each view names its entity, columns, slices or groups, default filters, and for time series the graphs and their lines. `POST /dashboards/<dashboard>/views/<view>/series` streams a time series view's graphs line by line, as each is computed: the configured graphs, or the ones a viewer changed or made. Share and retention lines take a threshold, the least denominator a day or week needs to show a value. Agent calls have A/B logs, a control call next to its variant calls, and A/B results by experiment and variant.
- The web dashboard: the list of dashboards, then each view as time series graphs, a table or logs, with a control panel for filters, slices, groups, columns and days. A table picks its columns from a tree with each field's description, a metric's mean, min, max, sum and count included as columns of their own for the CSV export, shows on the left what each row's entries have in common and above it what all of them do, opens the details of a column or a cell, and, with a time filter, adds earlier periods of the same length as rows. A viewer edits, adds and removes graphs and lines, their parameters and thresholds included, in a graph's settings. Each graph draws its lines as they come, and leaves out the last day or week while it is not over, which the graph's table shows as so far. Everything a viewer changes lives in the URL, so a refresh or a shared link shows the same view, and Reset view goes back to the config. Logs download as CSV, show a group's aggregated metadata and metrics, and an agent call's message history and system prompt. Telemetry sessions show as timelines: user, device, time span, the screens visited, and each event at its time into the visit. The top right says how long ago the data was pulled, with a button to pull now.

Built for small data. Each entity's entries are loaded whole into memory, and every request computes over all of them in Python. Entries, and answers up to a size set in `configs/metrics.json`, stay in memory until the next pull that changes the data, so repeated requests answer at once, but expect views to slow down once an entity holds thousands of entries. A real product would aggregate in the DB or send events to a third-party analytics tool.

See [REPO_ARCHITECTURE.md](REPO_ARCHITECTURE.md) for where everything goes.

## Run locally

Needs [uv](https://docs.astral.sh/uv/getting-started/installation/), which installs the right Python by itself, and Node.js 22 with npm.

```bash
make install     # install
make dev         # backend at http://127.0.0.1:8100, dashboard at http://127.0.0.1:3100
```

The first run creates the SQLite DB in `data/`, and every start migrates it to the latest schema.

On this test data branch, the backend never calls the service. It reads `data/demo.db` instead, test data written by `uv run python -m scripts.demo_data.generate` from the simulation in `scripts/demo_data/demo_data.json`. Run it before `make dev`, and again on another day, since the data ends when it runs.

To read the service, run it at the URL in `configs/system/change_feed.json`, and set the same `ANALYTICS_API_KEY` in this repo's `.env` (copy `.env.example`) and in the service's.

## License

MIT. See `LICENSE`.

The metrics core in `app/services/metrics/` is rewritten from `metrics_core` by Near AI, MIT licensed. Its notice is in `app/services/metrics/LICENSE`.
