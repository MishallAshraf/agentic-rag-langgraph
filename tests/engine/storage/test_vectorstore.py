"""Camillo Phase 1, Step 5 - The pgvector store (course topic 20).

    python -m unittest tests.engine.storage.test_vectorstore -v

Uses hand-made 384-number vectors, so no embedding model is downloaded. Checks
the promises retrieval relies on: nearest chunks come first, the metadata
filter (body chunks only) works, and one bot can never see or wipe another
bot's chunks.
"""

import os
import secrets
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
import tests._env  # noqa: E402, F401  (throwaway schema)
from engine.storage.vectorstore import VectorStore  # noqa: E402

DIM = 384


def unit(*weights) -> list[float]:
    """A vector pointing mostly along the first few axes, e.g. unit(1, 0.2)."""
    v = [0.0] * DIM
    for i, w in enumerate(weights):
        v[i] = float(w)
    return v


class VectorStoreTest(unittest.TestCase):
    def setUp(self):
        tag = secrets.token_hex(3)
        self.a, self.b = VectorStore(f"bot_a_{tag}"), VectorStore(f"bot_b_{tag}")
        self.a.add_embedded(
            ["near", "middle", "far", "refs"],
            ["about apples", "about pears", "about trains", "reference list"],
            [{"section": "body", "page": 1}, {"section": "body", "page": 2},
             {"section": "body", "page": 3}, {"section": "references", "page": 9}],
            [unit(1, 0.1), unit(1, 1), unit(0, 0, 1), unit(1)])
        self.b.add_embedded(["other"], ["bot b's chunk"], [{"section": "body"}], [unit(1)])

    def test_nearest_first_and_filtered(self):
        got = self.a.similarity_search_by_vector(unit(1), k=3, filter={"section": "body"})
        self.assertEqual([d.id for d in got], ["near", "middle", "far"])  # "refs" is closest but filtered out
        self.assertEqual(got[0].page_content, "about apples")
        self.assertEqual(got[0].metadata, {"section": "body", "page": 1})  # JSON numbers stay numbers

    def test_bots_are_isolated(self):
        self.assertNotIn("other", [d.id for d in self.a.similarity_search_by_vector(unit(1), k=10)])
        self.assertEqual([d.id for d in self.b.similarity_search_by_vector(unit(1), k=10)], ["other"])
        self.a.reset_collection()
        self.assertEqual(self.a.count(), 0)
        self.assertEqual(self.b.count(), 1)

    def test_searches_on_a_replica_and_falls_back_to_the_primary(self):
        from engine.storage import vectorstore
        primary = self.a.similarity_search_by_vector(unit(1), k=3)
        # The "replica" here is the same database through the read pool: the results
        # must be the same as from the primary.
        replica = VectorStore(self.a.collection, read_url=os.environ["DATABASE_URL"])
        self.assertIsNotNone(replica.read_pool)
        self.assertEqual([d.id for d in replica.similarity_search_by_vector(unit(1), k=3)], [d.id for d in primary])
        # A replica nobody answers on: the search still works, from the primary, and
        # the next searches don't wait for the replica again.
        dead = VectorStore(self.a.collection, read_url=os.environ["DATABASE_URL"] + " port=1 connect_timeout=1")
        old = vectorstore.REPLICA_WAIT_S, vectorstore._replica_down_until
        vectorstore.REPLICA_WAIT_S = 0.5
        try:
            with self.assertLogs("vectorstore", "WARNING"):
                self.assertEqual([d.id for d in dead.similarity_search_by_vector(unit(1), k=3)],
                                 [d.id for d in primary])
            start = time.monotonic()
            dead.similarity_search_by_vector(unit(1), k=3)
            self.assertLess(time.monotonic() - start, 0.4)
        finally:
            vectorstore.REPLICA_WAIT_S, vectorstore._replica_down_until = old

    def test_get_and_reingest(self):
        self.assertEqual([d.id for d in self.a.get(where={"section": "body"})], ["far", "middle", "near"])
        # Ingesting a chunk again replaces it instead of adding a duplicate.
        self.a.add_embedded(["near"], ["about green apples"], [{"section": "body"}], [unit(1, 0.1)])
        self.assertEqual(self.a.count(), 4)
        self.assertEqual(self.a.similarity_search_by_vector(unit(1), k=1, filter={"section": "body"})[0].page_content,
                         "about green apples")

    def test_stored_vectors_round_trip(self):
        ids, vectors = self.a.embeddings_of(where={"section": "references"})
        self.assertEqual(ids, ["refs"])
        self.assertEqual(vectors[0], unit(1))


if __name__ == "__main__":
    unittest.main()
