.PHONY: setup dev test lint format build docker-up docker-down terraform-plan helm-lint

setup:
	uv sync
	pnpm install

dev:
	@echo "PENDING: dev orchestration lands with the first implemented service."

test:
	cd apps/api && ../../.venv/bin/python -m pytest tests -q
	.venv/bin/python -m pytest apps/router/tests -q

lint:
	.venv/bin/ruff check apps/api apps/router

format:
	.venv/bin/ruff format apps/api apps/router

build:
	pnpm -r --if-present build

docker-up:
	docker compose up -d

docker-down:
	docker compose down

terraform-plan:
	@echo "PENDING: terraform modules are scaffolding with no resources."

helm-lint:
	@if command -v helm >/dev/null; then helm lint infrastructure/helm/Sluice; else echo "PENDING: helm not installed."; exit 1; fi
