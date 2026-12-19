"""Student accounts (Camillo Phase 2): an admin creates a student with a grade and a preferred
language, and the profile reaches the tutor on the student's first turn.

    python -m unittest tests.camillo.test_student_accounts -v

The turn is a stand-in graph that answers with the "About the student" note it was given, through
the real API, sign-in and the tutor's bot file. No LLM is called.
"""

import asyncio
import json
import secrets
import unittest
from typing import NotRequired
from unittest import mock

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import START, MessagesState, StateGraph

import tests._env  # noqa: F401  (before the engine reads its settings)
from engine.api import app as api
from engine.tutoring.profile import Profile
from engine.users.auth import AuthStore
from engine.users.manage_users import add_student
from tests.engine.api.test_student_view import sse
from tests.engine.users.test_auth import As

PASSWORD = secrets.token_urlsafe(16)


class State(MessagesState):
    student: NotRequired[str]


def echo_the_note():
    """A graph whose answer is the student note it received: what the tutor's prompt would get."""
    def agent(state):
        return {"messages": [AIMessage(state.get("student") or "(no note)")]}
    builder = StateGraph(State)
    builder.add_node("agent", agent)
    builder.add_edge(START, "agent")
    return builder.compile(checkpointer=InMemorySaver())


async def with_store(fn):
    store = await AuthStore().open()
    try:
        return await fn(store)
    finally:
        await store.close()


class StudentAccounts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        asyncio.run(with_store(lambda s: add_student(s, "amina", PASSWORD, 6, "roman_urdu")))

    def test_the_account_has_the_profile_and_the_tutor_only(self):
        async def look(store):
            users = {u["username"]: u for u in await store.list_users()}
            return users["amina"], await store.get_profile("amina")
        user, profile = asyncio.run(with_store(look))
        self.assertEqual((user["role"], user["bots"]), ("member", ["camillo_tutor"]))
        self.assertEqual(profile, Profile(6, "roman_urdu"))

    def test_bad_values_create_nothing(self):
        for grade, language, bots in ((13, "english", ("camillo_tutor",)), (6, "french", ("camillo_tutor",)),
                                      (6, "english", ("no_such_bot",))):
            with self.assertRaises(ValueError):
                asyncio.run(with_store(lambda s, g=grade, lang=language, b=bots:
                                       add_student(s, "bilal", PASSWORD, g, lang, b)))
        users = asyncio.run(with_store(lambda s: s.list_users()))
        self.assertNotIn("bilal", [u["username"] for u in users])

    def test_the_first_turn_gets_the_profile(self):
        async def graph_for(entry, who):
            return echo_the_note()
        with TestClient(api.app) as client:
            student = As(client)
            self.assertEqual(student.post("/auth/login", json={"username": "amina", "password": PASSWORD}).status_code, 200)
            bots = student.get("/v1/bots").json()
            self.assertEqual([b["id"] for b in (bots["bots"] if isinstance(bots, dict) else bots)], ["camillo_tutor"])
            thread = student.post("/v1/bots/camillo_tutor/threads").json()["thread_id"]
            with mock.patch.object(api.app.state.platform, "graph_for", graph_for):
                r = student.post(f"/v1/bots/camillo_tutor/threads/{thread}/messages", json={"text": "3/4 + 1/6"})
        done = sse(r.text)[-1]
        self.assertEqual(done[0], "done", r.text)
        self.assertIn("Grade 6", done[1]["answer"])
        self.assertIn("Preferred language: Roman Urdu", done[1]["answer"])
        self.assertNotIn("token", json.dumps([n for n, _ in sse(r.text)]))  # a student: checked answers only


if __name__ == "__main__":
    unittest.main()
