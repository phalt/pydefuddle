.PHONY: help install format check test pages parity parity-install sync-upstream clean open-coverage-report release

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-20s\033[0m %s\n", $$1, $$2}'

install: ## Install dependencies and git hooks
	uv sync --all-extras
	uv run pre-commit install

format: ## Format and lint code with ruff
	uv run ruff format .
	uv run ruff check --fix .

check: ## Check format and lint, as the pre-commit hook does
	uv run ruff format --check .
	uv run ruff check .

pages: ## Compare the output for every stored web page with upstream's (no Node needed)
	uv run pytest -q tests/parity/test_fixtures.py tests/parity/test_extractors.py

parity-install: ## Install the pinned upstream Defuddle (needs Node)
	npm ci --ignore-scripts --prefix parity

parity: ## Compare with upstream on generated HTML. Set PARITY_CASES and PARITY_SEED to search further
	PARITY_REQUIRED=1 uv run pytest tests/parity/test_differential.py

sync-upstream: ## Regenerate all upstream data. Set VERSION=0.20.0 (or latest) to move the pin
	uv run python scripts/sync_upstream.py $(VERSION)

test: ## Run tests with coverage
	uv run pytest --cov=pydefuddle --cov-report=html --cov-report=term-missing

open-coverage-report: ## Open HTML coverage report in browser
	open htmlcov/index.html

clean: ## Remove cache and build artifacts
	rm -rf .pytest_cache htmlcov dist .coverage __pycache__
	find . -name "*.pyc" -delete
	find . -name "__pycache__" -type d -exec rm -rf {} +
	rm -rf .coverage

release: ## Build and publish to PyPI
	uv build
	uv publish
