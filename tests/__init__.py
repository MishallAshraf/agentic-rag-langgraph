"""Point every test at a throwaway database schema and Redis prefix before any engine module loads.

The engine reads DATABASE_URL and REDIS_PREFIX once, when engine.storage is first imported. Python
imports this package before any suite in it, so the settings are in place whichever suite runs
first. Nothing here connects: suites that use Postgres import tests._env, which creates the schema
and drops it when the run ends. Suites that don't use it never touch the database.
"""

import os
import secrets

try:
    from psycopg.conninfo import make_conninfo
except ImportError:  # a machine without Postgres drivers (the laptop's quick suites) can't reach a database
    make_conninfo = None

BASE_URL = os.environ.get("TEST_DATABASE_URL") or os.environ.get(
    "DATABASE_URL", "postgresql://lampus:lampus@localhost:5432/lampus")
SCHEMA = f"test_{secrets.token_hex(4)}"

if make_conninfo is not None:
    os.environ["DATABASE_URL"] = make_conninfo(BASE_URL, options=f"-c search_path={SCHEMA},public")
os.environ["REDIS_PREFIX"] = f"{SCHEMA}:"  # rate limits, locks and caches apart from real ones
os.environ["QUOTA_TURNS_PER_DAY"] = "3"
