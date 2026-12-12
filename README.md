# Voice Coach AI analytics

Analytics for the Voice Coach AI service: a backend with its own DB that reads the service's change feed, and a web dashboard.

Work in progress. Today it has the scaffold: config, DB and migrations, a status check of the service at `GET /status` of the backend, and a dashboard with a menu of the configured dashboards. The feed reader and the dashboard views come next.

See [REPO_ARCHITECTURE.md](REPO_ARCHITECTURE.md) for where everything goes.

## Run locally

Needs [uv](https://docs.astral.sh/uv/getting-started/installation/), which installs the right Python by itself, and Node.js 22 with npm.

```bash
make install     # install
make dev         # backend at http://127.0.0.1:8100, dashboard at http://127.0.0.1:3100
```

The first run creates the SQLite DB in `data/`, and every start migrates it to the latest schema.

To read the service, run it at the URL in `configs/system/change_feed.json`, and set the same `ANALYTICS_API_KEY` in this repo's `.env` (copy `.env.example`) and in the service's.

## License

MIT. See `LICENSE`.
