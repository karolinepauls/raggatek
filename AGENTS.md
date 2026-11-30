# Guidance for coding agents

## Interaction with developers

Assume you're working with individuals on mid to senior level of experience. They don't need the basics explained but they are interested in the "why" rather than "what". They don't want to read overly verbose code.

Push back when encountering issues. Enter planning mode at will. Do not force solutions despite fundamental issues (e.g. missing dependency) - instead communicate the problem and ask for next steps.

Unless explicitly commanded by the user: do not commit code, do not switch branches, and do not push branches - leave it to the user to manage the repository.

Use British English (e.g. "centre", "behaviour", -ise suffixes like "parametrise").


## Code Structure & Design

The backend uses Python 3.13 with type annotations.

### Complexity management
Complexity ALWAYS needs to pay for itself, therefore:
- Do not create a class when a function is enough
- Functions don't have to be short for the sake of being short
- If a function implements a multi-step procedure, it can remain a single long function, divided into blocks
- Prefer decoupling over reuse, but don't duplicate unnecessarily - e.g. test fixtures exist for a reason - use them.

### Project layout
Models: all in api/models/. Register models in `api/models/__init__.py`. When importing models anywhere else in the project, always import them on top of the file from `api.models`.
API: view dir structure follows api path structure.

### Update schemas (PUT requests with all-optional fields)
Use `MISSING` for optional update fields: `field: T | MISSING = Field(default=MISSING)` (no `# type: ignore[assignment]` needed). Views use `model_dump(exclude_unset=True)` to distinguish "not provided" from "explicitly null".

### UPSERT (create-or-update)
Use Postgres `pg_insert().on_conflict_do_update().returning()` for true atomic upserts:
```python
from sqlalchemy.dialects.postgresql import insert as pg_insert

insert_stmt = pg_insert(Client).values(pub_id=id, **merged)
update_cols = {k: v for k, v in merged.items() if k not in ("pub_id", "created_at")}
stmt = insert_stmt.on_conflict_do_update(
    index_elements=[Client.pub_id],
    set_=update_cols,
)
await session.execute(stmt)
```
Because `on_conflict_do_update` still attempts an INSERT, `merged` must contain values for all NOT NULL columns. Fetch the existing row first and merge provided fields with existing values for partial-update upserts.

### SQLAlchemy identity map staleness
After an async upsert/commit, SQLAlchemy's identity map may return stale ORM objects (`expire_on_commit=False`). Call `session.expire_all()` and re-fetch with `select(...)` (eager-loading relationships with `joinedload` where the response schema reads related attributes) before serialising the response.

### Shared schemas
Keep reusable pydantic schemas in `api/api/schemas.py` (e.g. `Cursor` for keyset pagination). Validate incoming cursor strings with `Cursor.model_validate(...)` rather than manual `try/except` dict parsing, and serialise with `model_dump(mode="json")` so `datetime`/`UUID` fields encode correctly.

### API Clients & External Integrations
- Prefer module-level functions over client classes unless maintaining stateful session instances is strictly necessary.
- Global concurrency controls (such as `asyncio.Semaphore`) and client instances must be shared at module level rather than instantiated per object instance.
- Use exception hierarchies (e.g. for a hypothetical "Duff" API client: `DuffAPIError`, `DuffAPINetworkError(DuffAPIError)`, `DuffAPIConnectionError(DuffAPINetworkError)` and `DuffAPITimeoutError(DuffAPINetworkError)`) to avoid repetitive union catches across view handlers and retry predicates.
- **Isolated Retries:** Separate Tenacity retry decorators for rate limits (`HTTP 429`) and server/transport errors (`HTTP 5xx`, connection failures) so their retry counters and backoff schedules remain independent.
- **Upstream Error Translation:** Translate upstream integration failures (5xx and network drops) to appropriate client/dependency error codes (such as `HTTP 424 Failed Dependency`) rather than bubbling 5xx errors that trigger internal error alerts in Sentry.
- **Custom lightweight clients vs heavy third-party SDKs (e.g. OpenRouter):**
  Weigh custom light clients using standardised libraries (`httpx2`) and patterns (retries) over pulling a dependency. Ask for confirmation.

### Logging

Use `logstruct` for structured logging.

```python
import logstruct

log = logstruct.getLogger(__name__)

log.debug("A debug message")
log.info("An info message")
log.warning("A warning message with stack info", stack_info=True)
log.error("An error message with data (traditional)", extra={"log": "struct", "unrepresentable": logging})
log.critical("A critical message with data (kwargs)", log="struct", unrepresentable=logging)

try:
    ...
except UserNotFound:
    log.exception("User not found", user_id=user.id)
```

- Always standardise on `"public_id"` as the key when logging public entity UUIDs across log messages and contexts (e.g. `log.info("Persisted telemetry reading", public_id=str(record.public_id))`).

#### Context Variables & Scopes

Use `logstruct.context_scope` to attach contextual data to all log records within a code block:

```python
with logstruct.context_scope(request_id="1234"):
    log.info("has context", user="abc")

log.info("scope ended")
```

Contexts can be nested (inner scopes shadow outer scopes):
```python
with logstruct.context_scope(outer="outer", redefined="outer"):
    with logstruct.context_scope(inner="inner", redefined="inner"):
        log.info("inner context")
```

Modify the active context dynamically with `add_context`, `remove_context`, or `clear_scope`:
```python
logstruct.add_context(request_id="1234", user="abc")
log.info("has context")

logstruct.remove_context("user")
log.info("only request_id")

logstruct.clear_scope()
log.info("no context")
```

For FastAPI, pair a root context scope with each request via an app/router dependency using `logstruct.context_scope`.

See also: "Error handling".

### Error Handling
- Do not raise de-facto generic exceptions like `ValueError` unless required by a protocol you need to follow.
- Declare your own exceptions instead.
- Do not wrap every function in `try ... except ...`. If there is no way to handle an exception just let it propagate up the stack.

### Polymorphism & Interfaces
Polymorphism can be done in more ways than just subclassing

- Dispatch tables (dicts) - use them to dispatch based on a single or more than one value
- `functools.singledispatch` - use to dispatch on type

### Dependencies
Ask before adding depenencies. Use `uv`: `docker compose exec shell uv ...`.

Ask whether to pull depenencies like `EmailStr` which requires `email-validator`. If so, add it with `uv`.

### Import Conventions
- Avoid inline imports
- Always import on the top of a file. If import cycles happen, let the user resolve them.
- DB Models are always assumed to be safe to import (apart from importing models into other model modules, where they should be behind an `if TYPE_CHECKING:` guard)
- If DB models cause an import cycle, suggest a fix to the user but don't apply it - wait for confirmation instead

In order to avoid dependency cycles:
- Do not put non-query logic in models - this is the source of most dependency cycles in backend projects! Warn the user if they do so or try to force you to do so.


### Comments
- Do not overuse comments - comments should explain "why" not "what"
- "What" comments are permissible when doing something non-obvious or in tests to divide them into sections, e.g. "# Attempt to perform some action without admin permissions"


#### Docstrings
- Use Sphinx docstring conventions
- Do not include types if they're already in the signature
- Example: `:param token: user auth token`


### Secrets
Dev env secrets are present in the environment of running containers or in automatically-loaded env files and
are therefore available to the application.


## Tests

### Test Clarity
- People need to be able to understand your tests
- Factor repetitive test code into functions
- Factor repetitive endpoint calls, assertions, and deserialisations into dedicated async test helpers, see the following example for a hypothetical API:

```python
async def query_vehicles(
    client: AsyncClient,
    params: dict[str, Any] | None = None,
) -> VehicleListResponse:
    resp = await client.get("/v0/fleet/vehicles", params=params)
    assert resp.status_code == 200
    return VehicleListResponse.model_validate(resp.json())


async def query_telemetry(
    client: AsyncClient,
    vehicle_public_id: str | uuid.UUID,
    params: dict[str, Any] | None = None,
) -> TelemetryListResponse:
    resp = await client.get(f"/v0/fleet/vehicles/{vehicle_public_id}/telemetry", params=params)
    assert resp.status_code == 200
    return TelemetryListResponse.model_validate(resp.json())
```

### Unit Testing
Prefer integration testing unless testing algorithms, regular expressions, or other bits of code that don't touch the database. Do not mock the database but load it with data via fixtures.

### HTTP Mocking
Use `pytest-httpx2` (`httpx2_mock: respx.Router`) to mock outbound HTTP traffic in tests. It intercepts `httpcore2` transport calls cleanly without requiring custom transports or manual client patching:

```python
def test_endpoint(httpx2_mock: respx.Router) -> None:
    httpx2_mock.post("http://oem:3000/eligibility").respond(200, json={"status": "VALID"})
```

### Test Fixtures
- Always check if there is an already existing test fixture (typically in `backend/tests/conftest.py` and other `conftest.py` files under `backend/tests/`) before creating new test data fixtures/factories
- Group shared domain fixtures (e.g. `vehicle`, `enrolled_vehicle`) in directory-level `conftest.py` files so they can be reused across test modules.
- If a pytest test requires more than 1 fixture, prefer to place each requested fixture in its own line.


## Database

- Use transactions, until instructed otherwise - then ask to revise this bit of guidance.
- Use modern SQLAlchemy (not 1.4 and before). Use type annotations. Remember that type annotations mean that `nullable` is redundant.
- Use Postgres UPSERT for "create or update" if available, like so:

```
# top of file
from sqlalchemy.dialects.postgresql import insert as pg_insert

# in view/task/script code
pg_insert(T).values(values_from_input_schema).on_conflict_do_update(index_elements=[...], set_={values_from_schema_typically_the_same}).returning(T)
```

- Configure async session makers with `expire_on_commit=False` to prevent `MissingGreenlet` errors when accessing model attributes following commits in async handlers.
- Eager-load relationships used in response schemas (`joinedload(Document.client)`) to avoid async lazy-load errors when a response field reads a related model's attribute (e.g. `DocumentResponse.client_id` reads `client.pub_id`).
- Let the user generate and run database migrations (unless asked otherwise).
- When generating alembic migrations via autogenerate, pass a short revision id that is a human-readable alphanumeric string with underscores, up to 32 characters total (using `--rev-id`). If a migration requires changes, downgrade in the database and remove the migration script before re-generating. Example exec in the shell container: `alembic revision -m 'Add client and document' --rev-id 'client_document' --autogenerate`.
- **Keyset Pagination ($N+1$ Lookahead):**
  - Use keyset/cursor pagination on indexed columns (e.g. `created_at`) rather than `OFFSET`.
  - Fetch `limit + 1` records: if $N+1$ records are returned, trim to $N$ and use the $(N+1)$-th element's timestamp as the `next_cursor` (paired with `created_at <= cursor`). If $\le N$ records are returned, `next_cursor` is `None`.
  - Encapsulate query augmentation and cursor extraction in reusable pagination helpers (e.g. `query_paginated`).


## Running commands in the backend context

All `docker compose exec shell ...` commands will automatically be scoped to the backend/ directory.

- Run lints via `make api-lint FIX=1`. (FIX optional)
- Run type checking via `make api-typecheck`.
- Run tests via `make api-test` (runs with --showlocals).
- Run all via `make api-check`.
- Run custom commands (like uv) via `docker compose exec shell ...`.
