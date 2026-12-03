"""Tests never reach the real database or Redis keys, whichever suite runs first.

    python -m unittest tests.test_isolation -v

Needs no running database: it checks the addresses the engine will use, not a connection.
"""

import unittest

import tests

try:
    from engine.storage import db, shared
except ImportError:  # no Postgres drivers here, so nothing can reach a database anyway
    db = shared = None


@unittest.skipIf(db is None, "Postgres drivers not installed")
class Isolation(unittest.TestCase):
    def test_the_engine_uses_this_runs_throwaway_schema(self):
        self.assertIn(f"search_path={tests.SCHEMA}", db.DATABASE_URL)

    def test_redis_keys_carry_this_runs_prefix(self):
        self.assertEqual(shared.PREFIX, f"{tests.SCHEMA}:")


if __name__ == "__main__":
    unittest.main()
