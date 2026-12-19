"""The Camillo tutor's bot file (Camillo Phase 2, "Tutor bot file").

    python -m unittest tests.camillo.test_tutor_bot -v

Each setting is one a benchmark measured; this test keeps the file and those settings the same,
and checks the tutor appears in the app's bot list. No LLM is called.
"""

import asyncio
import secrets
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

import tests._env  # noqa: F401  (before the engine reads its settings)
from camillo.bench.bench_tokens import CHECK_MATH_RULE, HINT_RULE, TUTOR_PROMPT
from engine.api import app as api
from engine.bot_config import load_bot
from engine.users.auth import AuthStore
from tests.engine.users.test_auth import As

FILE = Path(__file__).resolve().parents[2] / "bots" / "camillo_tutor.yaml"
PASSWORD = secrets.token_urlsafe(16)


class TutorFile(unittest.TestCase):
    bot = load_bot(FILE)

    def test_the_prompt_is_the_measured_one(self):
        self.assertEqual(self.bot.system_prompt.strip(), "\n".join([TUTOR_PROMPT, CHECK_MATH_RULE, HINT_RULE]))

    def test_each_measured_setting(self):
        b = self.bot
        self.assertEqual(b.id, "camillo_tutor")
        self.assertEqual(b.tools, ["search_knowledge", "check_math"])             # ADR 0040
        self.assertEqual(b.approval_required, [])
        self.assertTrue(b.search_first)                                          # ADR 0039
        self.assertTrue(b.verify_answers)                                        # Step 7, ADR 0037
        self.assertEqual(b.thinking, "always")                                   # ADR 0037
        self.assertTrue(b.trim_old_passages)                                     # ADR 0042
        self.assertEqual(b.context_budget_tokens, 6000)                          # ADR 0041, 0046
        self.assertTrue(b.hints_not_answers)                                     # ADR 0044
        self.assertEqual((b.knowledge.folder, b.knowledge.collection, b.knowledge.language),
                         ("camillo", "prealgebra", "English"))                    # ADR 0033, 0034
        self.assertIsNone(b.research)

    def test_it_matches_the_benchmarks_stand_in(self):
        from camillo.bench.bench_tokens import tutor_bot

        stand_in = tutor_bot(hints="check")
        for field in ("system_prompt", "tools", "search_first", "verify_answers", "thinking",
                      "hints_not_answers", "knowledge"):
            self.assertEqual(getattr(self.bot, field), getattr(stand_in, field), field)


class TutorInTheApp(unittest.TestCase):
    def test_the_tutor_is_in_the_bot_list(self):
        async def make_admin():
            store = await AuthStore().open()
            await store.create_user("tutor_checker", PASSWORD, "admin")
            await store.close()
        asyncio.run(make_admin())
        with TestClient(api.app) as client:
            admin = As(client)
            self.assertEqual(admin.post("/auth/login", json={"username": "tutor_checker",
                                                             "password": PASSWORD}).status_code, 200)
            bots = admin.get("/v1/bots").json()
        ids = [b["id"] for b in (bots["bots"] if isinstance(bots, dict) else bots)]
        self.assertIn("camillo_tutor", ids)


if __name__ == "__main__":
    unittest.main()
