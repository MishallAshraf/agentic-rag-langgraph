"""Step 16, nothing unchecked on screen: a student's browser gets only checked answers.

    python -m unittest tests.engine.api.test_student_view -v

The turn is a small stand-in graph with the real node names: a search result, a first draft
that the fact check removes, and a second answer that passes. No LLM is called.
"""

import asyncio
import json
import secrets
import unittest
from typing import NotRequired
from unittest import mock

from fastapi.testclient import TestClient
from langchain_core.language_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, RemoveMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.types import Command

import tests._env  # noqa: F401  (before the engine reads its settings)
from engine.api import app as api
from engine.api import streaming
from engine.users.auth import AuthStore
from tests.engine.users.test_auth import As

DRAFT = "DRAFTWORD the answer is x equals 8"
FINAL = "FINALWORD add 5 to both sides first, then tell me what you get"
PASSWORDS = {name: secrets.token_urlsafe(16) for name in ("pupil", "headteacher")}


class State(MessagesState):
    feedback: NotRequired[str]


def stand_in_graph():
    """tools -> agent (streams a draft) -> check_answer (removes it) -> agent (streams the final) -> END."""
    model = GenericFakeChatModel(messages=iter([AIMessage(DRAFT), AIMessage(FINAL)]))

    def tools(state):
        return {"messages": [ToolMessage("A passage about equations.", name="search_knowledge", tool_call_id="1")]}

    async def agent(state):
        return {"messages": [await model.ainvoke(state["messages"])]}

    def check_answer(state):
        if state.get("feedback"):
            return Command(goto=END)
        return Command(goto="agent", update={"messages": [RemoveMessage(id=state["messages"][-1].id)],
                                             "feedback": "unsupported"})

    builder = StateGraph(State)
    builder.add_node("tools", tools)
    builder.add_node("agent", agent)
    builder.add_node("check_answer", check_answer, destinations=("agent", END))
    builder.add_edge(START, "tools")
    builder.add_edge("tools", "agent")
    builder.add_edge("agent", "check_answer")
    return builder.compile(checkpointer=InMemorySaver())


def sse(body: str) -> list[tuple[str, dict]]:
    events, name = [], None
    for line in body.splitlines():
        if line.startswith("event:"):
            name = line.split(":", 1)[1].strip()
        elif line.startswith("data:") and name:
            events.append((name, json.loads(line.split(":", 1)[1])))
    return events


async def make_users():
    store = await AuthStore().open()
    await store.create_user("pupil", PASSWORDS["pupil"], "member")
    await store.create_user("headteacher", PASSWORDS["headteacher"], "admin")
    await store.grant("pupil", "architecture_guide")
    await store.close()


class StudentView(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        asyncio.run(make_users())
        cls.client = TestClient(api.app).__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)

    def turn(self, name: str) -> list[tuple[str, dict]]:
        user = As(self.client)
        self.assertEqual(user.post("/auth/login", json={"username": name, "password": PASSWORDS[name]}).status_code, 200)
        thread = user.post("/v1/bots/architecture_guide/threads").json()["thread_id"]

        async def graph_for(entry, who):
            return stand_in_graph()
        with mock.patch.object(api.app.state.platform, "graph_for", graph_for):
            r = user.post(f"/v1/bots/architecture_guide/threads/{thread}/messages", json={"text": "Solve 2x - 5 = 11"})
        self.assertEqual(r.status_code, 200, r.text)
        return sse(r.text)

    def test_a_student_never_receives_the_removed_draft_or_the_steps(self):
        events = self.turn("pupil")
        names = [n for n, _ in events]
        self.assertNotIn("token", names)
        self.assertNotIn("DRAFTWORD", json.dumps(events))
        stages = [d["stage"] for n, d in events if n == "status"]
        self.assertTrue(set(stages) <= {"received", "working", "checking"}, stages)
        self.assertEqual(names[-1], "done")
        self.assertEqual(events[-1][1]["answer"], FINAL)

    def test_an_admin_still_sees_the_draft_and_the_steps(self):
        events = self.turn("headteacher")
        self.assertIn("DRAFTWORD", "".join(d["text"] for n, d in events if n == "token"))
        self.assertIn("tool_result", [d["stage"] for n, d in events if n == "status"])
        self.assertEqual(events[-1][1]["answer"], FINAL)


class ForStudents(unittest.TestCase):
    def test_deny_by_default_and_progress_once(self):
        async def stream():
            for name, data in [("status", {"stage": "received"}),
                               ("status", {"stage": "tool_call", "name": "search_knowledge", "args": {"query": "q"}}),
                               ("token", {"message_id": "1", "text": "draft"}),
                               ("status", {"stage": "tool_result", "name": "search_knowledge"}),
                               ("status", {"stage": "fact_check", "result": "revising"}),
                               ("status", {"stage": "something_new", "secret": "x"}),
                               ("sources_preview", {"text": "x"}),
                               ("done", {"answer": "ok", "sources": [], "guard": "ok"})]:
                yield streaming.event(name, data)

        async def collect():
            return [(e.event, json.loads(e.data)) for e in [x async for x in streaming.for_students(stream())]]
        self.assertEqual(asyncio.run(collect()), [("status", {"stage": "received"}), ("status", {"stage": "working"}),
                                                  ("status", {"stage": "checking"}),
                                                  ("done", {"answer": "ok", "sources": [], "guard": "ok"})])


if __name__ == "__main__":
    unittest.main()
