.PHONY: setup test test-quick test-browser test-live test-v4 schema validate services

setup:
	uv sync --locked --group dev

test:
	uv run pytest

# Tiered tests; see apps/research-explorer/README.md section 5.
test-quick test-browser test-live test-v4:
	uv run python apps/research-explorer/scripts/run_tests.py $(@:test-%=%)

schema:
	uv run research-network schema

validate:
	uv run research-network validate --input tests/fixtures/synthetic_graph.json --output reports/runs/synthetic-validation.json

services:
	docker compose up -d neo4j
