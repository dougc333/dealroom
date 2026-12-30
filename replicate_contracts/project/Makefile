# Shortcuts for the usual commands; `make` alone lists them.
.DEFAULT_GOAL := help
.PHONY: help install format lint typecheck test test-integration check

help: ## List the targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-18s %s\n", $$1, $$2}'

install: ## Install the dependencies, dev tools included
	uv sync

format: ## Rewrite the code layout and sort the imports
	uv run ruff format .
	uv run ruff check --fix --select I .

lint: ## Check the code with Ruff, without changing it
	uv run ruff check .
	uv run ruff format --check .

typecheck: ## Check the type hints with ty (src and scripts)
	uv run ty check

test: ## Run the offline tests
	uv run pytest

test-integration: ## Run the integration tests: paid API calls, needs Docker Compose
	@echo "These tests call the OpenAI API (paid) and need Docker Compose running."
	uv run pytest -m integration

check: lint typecheck test ## Everything CI runs: lint, format check, types, tests
