.DEFAULT_GOAL := help

UV ?= uv

IMAGE ?= simply-simplify-language
PORT ?= 8080
MUTATE_PATTERN ?=

.PHONY: help sync install format format-check lint typecheck deps-check test check mutate pre-commit run docker-build docker-run

help: ## Show available targets
	@awk 'BEGIN {FS = ":.*## "; print "Usage: make [target]\n\nTargets:"} /^[a-z-]+:.*## / {printf "  %-16s %s\n", $$1, $$2}' "$(strip $(MAKEFILE_LIST))"

sync: ## Install locked dependencies
	$(UV) sync --locked

install: sync ## Install locked dependencies and Git hooks
	$(UV) run --locked pre-commit install

format: ## Format Python files with Ruff
	$(UV) run --locked ruff format .

format-check: ## Check Python formatting with Ruff
	$(UV) run --locked ruff format --check .

lint: ## Check Python lint rules with Ruff
	$(UV) run --locked ruff check .

typecheck: ## Check Python types with ty
	$(UV) run --locked ty check

deps-check: ## Check declared and used dependencies with deptry
	$(UV) run --locked deptry .

test: ## Run the test suite
	$(UV) run --locked pytest

check: ## Run formatting, lint, type, dependency, and test checks
	$(MAKE) --no-print-directory format-check
	$(MAKE) --no-print-directory lint
	$(MAKE) --no-print-directory typecheck
	$(MAKE) --no-print-directory deps-check
	$(MAKE) --no-print-directory test

mutate: ## Run mutation tests cleanly (set MUTATE_PATTERN to scope)
	rm -rf mutants
	$(UV) run --locked mutmut run $(if $(MUTATE_PATTERN),'$(MUTATE_PATTERN)',)

pre-commit: ## Run commit hooks against all files
	SKIP=no-commit-to-branch $(UV) run --locked pre-commit run --all-files

run: ## Run the Streamlit app locally
	$(UV) run streamlit run _streamlit_app/sprache-vereinfachen.py

docker-build: ## Build the Docker image
	docker build -t $(IMAGE) .

docker-run: ## Run the Docker container
	docker run --rm -p $(PORT):8501 --env-file _streamlit_app/.env $(IMAGE)
