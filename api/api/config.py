from enum import Enum
from pathlib import Path

from typenv import Env


class Environment(Enum):
    test = "test"
    dev = "dev"
    prod = "prod"


env_path = Path(__file__).parent.parent / "env"
env = Env()

ENVIRONMENT = Environment(env.str("ENVIRONMENT"))

if ENVIRONMENT in (Environment.test, Environment.dev):
    for env_file in env_path.glob("*.env"):
        env.read_env(str(env_file))

POSTGRES_USER = env.str("POSTGRES_USER")
POSTGRES_PASSWORD = env.str("POSTGRES_PASSWORD")
POSTGRES_SERVER = env.str("POSTGRES_SERVER")
POSTGRES_PORT = env.str("POSTGRES_PORT")
POSTGRES_DB = env.str("POSTGRES_DB")

POSTGRES_POOL_SIZE = env.int("POSTGRES_POOL_SIZE", default=30)
# Overflow connections are closed (not returned to pool) once checked back in, so they're for spikes, not
# sustained load.
POSTGRES_POOL_OVERFLOW = env.int("POSTGRES_POOL_OVERFLOW", default=20)
# Seconds to wait for a connection from the pool before raising TimeoutError when the pool is exhausted. Low
# values fail fast; high values queue requests.
POSTGRES_POOL_TIMEOUT = env.int("POSTGRES_POOL_TIMEOUT", default=10)
# Idle connection max lifetime.
POSTGRES_POOL_RECYCLE = env.int("POSTGRES_POOL_RECYCLE", default=10)

CORS_ORIGINS: list[str] = env.list("CORS_ORIGINS", default=[])

OPENROUTER_API_KEY = env.str("OPENROUTER_API_KEY", default="")
OPENROUTER_BASE_URL = env.str("OPENROUTER_BASE_URL", default="https://openrouter.ai/api/v1")
OPENROUTER_EMBEDDING_MODEL = env.str("OPENROUTER_EMBEDDING_MODEL", default="perplexity/pplx-embed-v1-0.6b")
OPENROUTER_SUMMARY_MODEL = env.str("OPENROUTER_SUMMARY_MODEL", default="google/gemma-4-26b-a4b-it:free")
OPENROUTER_SUMMARY_FALLBACK_MODEL = env.str(
    "OPENROUTER_SUMMARY_FALLBACK_MODEL", default="mistralai/mistral-nemo"
)
OPENROUTER_CONCURRENCY = env.int("OPENROUTER_CONCURRENCY", default=5)

QDRANT_HOST = env.str("QDRANT_HOST", default="qdrant")
QDRANT_PORT = env.int("QDRANT_PORT", default=6333)
QDRANT_COLLECTION = env.str("QDRANT_COLLECTION", default="documents")


def qdrant_url() -> str:
    """Build Qdrant REST base URL."""
    return f"http://{QDRANT_HOST}:{QDRANT_PORT}"


def postgres_url(db: str | None = None) -> str:
    """Build Postgres connection URL to the selected ``db`` or ``POSTGRES_DB`` by default."""
    if db is None:
        db = POSTGRES_DB
    return f"postgresql+psycopg://{POSTGRES_USER}:{POSTGRES_PASSWORD}@{POSTGRES_SERVER}:{POSTGRES_PORT}/{db}"
