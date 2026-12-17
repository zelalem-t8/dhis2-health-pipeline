SHELL := /bin/bash
DBT := set -a && source .env && set +a && cd dbt && uv run --project .. dbt

.PHONY: help setup db migrate extract transform freshness test pipeline superset dashboard lint check assistant-index assistant-eval ask assistant-web

help:  ## show this help
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-16s %s\n", $$1, $$2}'

setup:  ## install Python dependencies, including the assistant
	uv sync --group assistant

db:  ## create database and roles on local PostgreSQL (superuser, once)
	./scripts/bootstrap_db.sh

migrate:  ## create or upgrade raw and meta schemas
	uv run python -m etl migrate

extract:  ## extract from DHIS2 into raw tables
	uv run python -m etl run

transform:  ## build dbt models and run data tests
	$(DBT) build --profiles-dir .

freshness:  ## check that raw data is recent
	$(DBT) source freshness --profiles-dir .

pipeline: migrate extract transform  ## full run: migrate, extract, transform

superset:  ## start Superset on SUPERSET_PORT (default 8089)
	docker compose -f superset/docker-compose.yml up -d --build

dashboard:  ## create or update the Superset dashboard
	uv run python superset/bootstrap_dashboard.py

assistant-index:  ## build or refresh the assistant's indicator search index
	uv run --group assistant python -m assistant index

assistant-eval:  ## score indicator search against the test questions
	uv run --group assistant python -m assistant eval-search

assistant-web:  ## run the chat page on http://localhost:8090
	uv run --group assistant uvicorn assistant.web:app --host 127.0.0.1 --port 8090

ask:  ## answer a question, e.g. make ask Q="Which districts dropped in ANC 3 coverage?"
	uv run --group assistant python -m assistant ask "$(Q)"

test:  ## unit tests
	uv run --group assistant pytest -q

lint:  ## lint Python code
	uv run ruff check .

check: lint test  ## lint and unit tests
