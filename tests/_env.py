"""Creates the throwaway schema named in tests/__init__.py, for suites that use Postgres.

tests/__init__.py has already pointed DATABASE_URL and REDIS_PREFIX at this run's schema (Python
imports the package first). Importing this module creates the schema and drops it again when the
run ends, so runs never see each other's rows, and suites run together share one throwaway user
database (with different usernames).
"""

import atexit
import sys
import tempfile
from pathlib import Path

import psycopg

from tests import BASE_URL as _BASE_URL
from tests import SCHEMA

TMP = Path(tempfile.mkdtemp())

with psycopg.connect(_BASE_URL, autocommit=True) as _conn:
    _conn.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")


@atexit.register
def _drop_schema():
    with psycopg.connect(_BASE_URL, autocommit=True) as conn:
        conn.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")


# If the engine read its settings before tests/__init__.py ran, the tests would write to the real
# database. Fail loudly instead.
_db = sys.modules.get("engine.storage.db")
if _db is not None and SCHEMA not in _db.DATABASE_URL:
    raise RuntimeError("engine.storage.db loaded before the test settings; tests would use the real database")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
