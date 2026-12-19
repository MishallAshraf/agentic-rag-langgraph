"""Camillo Phase 2, Step 14c - a model per job (course topic 15).

    python -m unittest tests.engine.test_model_choice -v

No database or real model: checks that the tutor's own model answers while the checks stay
on the main model.
"""

import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel  # noqa: E402
from langchain_core.messages import AIMessage, HumanMessage  # noqa: E402
from langchain_core.runnables import RunnableLambda  # noqa: E402


class Recording(FakeMessagesListChatModel):
    """Scripted replies; records which structured-output schemas were asked of it. Its input
    check fails, which lets the message through."""

    schemas: list = []

    def bind_tools(self, tools, **kwargs):
        return self

    def with_structured_output(self, schema, **kwargs):
        self.schemas.append(schema.__name__)

        async def unavailable(_messages):
            raise ConnectionError("no classifier in this test")
        return RunnableLambda(unavailable)


class AgentModelTest(unittest.TestCase):
    def test_the_tutor_answers_with_its_own_model_and_the_checks_stay_on_the_main_one(self):
        from langgraph.checkpoint.memory import InMemorySaver

        from engine.agent import guarded
        from engine.bot_config import BotConfig

        main = Recording(responses=[AIMessage("from the main model")], schemas=[])
        tutor = Recording(responses=[AIMessage("from the tutor's model")], schemas=[])
        bot = BotConfig(id="model_bot", name="t", description="t", system_prompt="t", tools=[])
        graph = guarded.build_graph(bot, [], main, InMemorySaver(), agent_llm=tutor)
        config = {"configurable": {"thread_id": "model_bot:t1"}}

        async def turn():
            await graph.ainvoke({"messages": [HumanMessage("kasr kia h")]}, config)
            return (await graph.aget_state(config)).values
        state = asyncio.run(turn())

        self.assertEqual(state["messages"][-1].text, "from the tutor's model")
        self.assertIn("Verdict", main.schemas)  # the fact check
        self.assertIn("InputCheck", main.schemas)
        self.assertEqual(tutor.schemas, [])

    def test_without_one_the_agent_uses_the_main_model(self):
        from langgraph.checkpoint.memory import InMemorySaver

        from engine.agent import guarded
        from engine.bot_config import BotConfig

        main = Recording(responses=[AIMessage("from the main model")], schemas=[])
        bot = BotConfig(id="model_bot", name="t", description="t", system_prompt="t", tools=[])
        graph = guarded.build_graph(bot, [], main, InMemorySaver())
        config = {"configurable": {"thread_id": "model_bot:t2"}}

        async def turn():
            await graph.ainvoke({"messages": [HumanMessage("kasr kia h")]}, config)
            return (await graph.aget_state(config)).values
        self.assertEqual(asyncio.run(turn())["messages"][-1].text, "from the main model")


if __name__ == "__main__":
    unittest.main()
