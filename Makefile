PROFILE ?=
PROFILE_FLAG = $(if $(PROFILE),--profile $(PROFILE))
FIX ?= 0

.PHONY: build dev dev-bg shell api-tty api-lint api-format api-typecheck api-test api-check

# Containers
build:
	docker compose --profile "*" build

dev:
	docker compose $(PROFILE_FLAG) up

dev-bg:
	docker compose $(PROFILE_FLAG) up -d

shell:
	docker compose exec shell bash

api-tty:
	docker compose run --use-aliases --service-ports api bash -c '\
	uv pip install pdbpp && \
	exec uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload --log-level info'

db:
	PGPASSWORD=api psql -h 127.0.0.1 -p 5432 -U api -d api

# Backend Checks (pass FIX=1 to apply auto-fixes)
api-lint:
ifeq ($(FIX),1)
	docker compose run --rm shell bash -c 'ruff check --show-fixes --fix'
else
	docker compose run --rm shell bash -c 'ruff check --show-fixes'
endif

api-format:
ifeq ($(FIX),1)
	docker compose run --rm shell bash -c 'ruff format'
else
	docker compose run --rm shell bash -c 'ruff format --check --diff'
endif

api-typecheck:
	docker compose run --rm shell bash -c 'mypy .'

api-test:
	docker compose run --rm shell pytest tests/ --showlocals

api-check: api-lint api-format api-typecheck api-test
