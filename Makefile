.PHONY: help install hooks run test lint format typecheck check

help: ## List the targets
	@grep -E '^[a-z]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-10s %s\n", $$1, $$2}'

install: ## Install the locked runtime and dev dependencies, enable the git hooks
	uv sync --locked
	git config core.hooksPath .githooks

hooks: ## Point git at the versioned hooks in .githooks/
	git config core.hooksPath .githooks

run: ## Start the dev server on http://127.0.0.1:8000 (no API key needed)
	uv run uvicorn skipwise.web.app:create_app --factory --reload

test: ## Run the test suite
	uv run pytest

lint: ## Check formatting and lint rules
	uv run ruff format --check .
	uv run ruff check .

format: ## Apply formatting and safe lint fixes
	uv run ruff format .
	uv run ruff check --fix .

typecheck: ## Strict static type check
	uv run mypy

check: lint typecheck test ## Everything CI would run; run before every commit
