.DEFAULT_GOAL := help

UV ?= uv

IMAGE ?= simply-simplify-language
PORT ?= 8080

.PHONY: help sync install format format-check lint test check pre-commit run docker-build docker-run

help: ## Show available targets
	@awk 'BEGIN {FS = ":.*## "; print "Usage: make [target]\n\nTargets:"} /^[a-z-]+:.*## / {printf "  %-16s %s\n", $$1, $$2}' "$(strip $(MAKEFILE_LIST))"

sync: ## Install locked dependencies
	$(UV) sync --locked

install: sync ## Install locked dependencies and Git hooks
	$(UV) run --locked pre-commit install --hook-type pre-commit --hook-type pre-push

format: ## Format Python files with Ruff
	$(UV) run --locked ruff format .

format-check: ## Check Python formatting with Ruff
	$(UV) run --locked ruff format --check .

lint: ## Check Python lint rules with Ruff
	$(UV) run --locked ruff check .

test: ## Run the test suite
	$(UV) run --locked pytest

check: ## Run formatting checks, lint, and tests
	$(MAKE) --no-print-directory format-check
	$(MAKE) --no-print-directory lint
	$(MAKE) --no-print-directory test

pre-commit: ## Run commit hooks against all files
	$(UV) run --locked pre-commit run --all-files

run: ## Run the Streamlit app locally
	$(UV) run streamlit run _streamlit_app/sprache-vereinfachen.py

docker-build: ## Build the Docker image
	docker build -t $(IMAGE) .

docker-run: ## Run the Docker container
	docker run --rm -p $(PORT):8501 --env-file _streamlit_app/.env $(IMAGE)
