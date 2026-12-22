.PHONY: install hooks build check lint format test run clean

install:
	uv sync --all-extras

# Point git at the versioned hooks: gitleaks refuses a commit that holds a secret.
hooks:
	git config core.hooksPath .githooks

build:
	uv build

# Run it on the PC before merging and before tagging: nothing on GitHub does.
check: lint test

lint:
	uv run ruff check src tests
	uv run ruff format --check src tests
	uv run mypy

format:
	uv run ruff format src tests
	uv run ruff check --fix src tests

test:
	uv run pytest

run:
	uv run mcp-gpt-image

clean:
	rm -rf dist .pytest_cache .ruff_cache .mypy_cache
	find src tests -name __pycache__ -type d -exec rm -rf {} +
