# raggatek

Semantic document indexing service with omnisearch.

**tl;dr:**:

- To start the stack, check [Quickstart](#quickstart) below.
- API docs: http://localhost:8000/docs
- Postgres as the main DB - connect via `make db`.
- Qdrant for embeddings and full text search - Dashboard at: http://localhost:6333/dashboard
- To load data, run e.g. `./scripts/load_bbc.py 1 20` to load files from 1 to 20. You will need to provide
  `OPENROUTER_API_KEY=` in ./api/env/local.env. Ideally, restrict this key's budget to $20. It's plenty for our use.
- To monitor the app, `docker compose logs -f`
- To test search, check out [Search utilities](#search-utilities).

## Implementation-specific decisions

- **DIY**: instead of heavy dependencies, most 3rd party API client code is generated. This was actually suggested by
  the agent. A sign of our times.
- Tests do not pollute the dev DB or dev document indexes, and do not start jobs in the dev worker.
- Utility makefile commands.
- Utility scripts in ./scripts - runnable on the host.

### Implementation-specific shortcuts

- Semaphores are in-process rather than distributed.
- In-process embedding vector cache.
- DBOS runs with default settings in the worker only; the API enqueues via a DBOS client in the request transaction.
- No cleanup job on document deletion.
- Document text stored in Postgres rather than in a bucket.
- Text similarity reranking is a generated hodgepodge.

## Assumptions/Opinions (coming from my not-yet-released project template)

### App Opinions

- **Containers:** Non-root UID=1000 execution with volume caching; dedicated `shell` container available for development
  tasks and LSP servers.
- **Project layout:** Backend in the `api` dir. Flat application layout without the redundant `api/src` directory (`src`
  is only helpful in libraries where tests must not import workdir files).
- **API base**: `api/`, making resource paths look like `api/v0/some-resource/...`
- **CORS** configured via comma-separated `CORS_ORIGINS` with no unsafe default in code (`api/env/common.env` provides
  dev defaults only).
- **Logging:** `logstruct` structured logging paired with FastAPI request context scopes via `logstruct.context_scope`.
  When logging record IDs, `public_id`, rather than `id` is used.
- **Config:** `typenv` used rather than FastAPI's config, since the former supports multiple env files. Env files loaded
  by the app to support env changes without container restarts.
- SQLAlchemy 2.0 with native PostgreSQL types (`PGUUID`, `JSONB`, `TIMESTAMPTZ`).
- BIGINT PKs (`id`) with indexed public-facing UUIDs (`public_id`).
- Makefile used. App commands are prefixed with `api`, in case one wants to add a frontend.

### Testing/checking opinions

- Mypy, Pytest and Ruff used. Check pyproject.toml for configuration.
- **Fast template database restoration:** The test database runs migrations and saves the result in a template database,
  which is then used to quickly restore the test DB between tests.
- **HTTP transport mocking (`pytest-httpx2`):** Uses `httpx2_mock` (`respx.Router`) to intercept `httpcore2` transport
  calls without monkeypatching client classes.

### No opinions/exercise for the reader

- Frontend is missing.
- Authentication is omitted.
- No metrics/telemetry library.

## Quickstart

### Start the stack

```bash
# Start the database and the API  (runs Alembic migrations via the migrate profile)
make dev PROFILE=migrate
# Same but in background
make dev-bg PROFILE=migrate
```
This runs:
* **API:** `http://localhost:8000` (Docs: `http://localhost:8000/docs`)
* **PostgreSQL:** `localhost:5432`

### Get a shell

```bash
# Start a shell to interact with the API project anyhow.
make shell
```
Underneath this starts a new shell in a special `shell` container.

To make the shell feel like your own, check the `docker-compose.override.example.yml` file.

### Interactive API Debugging
```bash
# Run API with an interactive TTY and hot-reloading with pdbpp installed
make api-tty
```

## Search utilities

With the stack running, these host scripts query the live API; both accept `API_URL` to target another server.

```bash
# Formatted /search results; the optional second argument is the limit (default 10)
./scripts/omnisearch.sh "address proof" 5

# Relevance, cold/warm cache latency and concurrency benchmarks
./scripts/benchmark_search.py
```

For index tuning, `./scripts/seed_junk_clients.py --explain "needle.haystack"` runs `EXPLAIN ANALYZE` on the fuzzy client query (needs DB env configured).

## Testing, linting, typechecking commands

All quality and test commands execute inside containerised environments:

```bash
# Run all backend checks (lint, format, typecheck, tests)
make api-check
make api-check FIX=1    # FIX=1 enables Ruff auto-fixes

# Targeted commands
make api-test
make api-typecheck      # Run MyPy type checking
make api-lint FIX=1     # Run Ruff (with Ruff auto-fixes on)
```
