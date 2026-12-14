# One command to install, one to run. Both work from a fresh clone.
.PHONY: install dev check fix

install:  ## Python deps (with dev tools) and the dashboard's npm deps
	uv sync
	npm ci --prefix dashboard

dev:  ## backend and dashboard together; ports in configs/system/
	uv run dev

check:  ## every CI check
	uv run codespell
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy
	uv run pytest
	npm --prefix dashboard run lint
	npm --prefix dashboard run type-check
	npm --prefix dashboard run build

fix:  ## fix lint and format
	uv run ruff check . --fix
	uv run ruff format .
