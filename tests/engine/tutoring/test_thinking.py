"""Camillo Phase 2, Step 14 - thinking only where it helps (course topic 14).

    python -m unittest tests.engine.tutoring.test_thinking -v

No database or real model: checks the settings sent to OpenRouter.
"""

import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel  # noqa: E402
from langchain_core.runnables import RunnableLambda  # noqa: E402

from engine.llm import OPENROUTER_BASE_URL, get_llm, without_thinking  # noqa: E402


@mock.patch.dict(os.environ, {"LLM_BASE_URL": OPENROUTER_BASE_URL})
class ThinkingSettingTest(unittest.TestCase):
    def test_default_leaves_the_models_own_setting(self):
        self.assertNotIn("reasoning", get_llm().extra_body or {})

    def test_a_reasoning_setting_is_sent_with_the_fallback_list(self):
        body = get_llm(reasoning={"max_tokens": 200}).extra_body
        self.assertEqual(body["reasoning"], {"max_tokens": 200})
        self.assertIn("models", body)

    def test_without_thinking_turns_it_off_on_a_copy(self):
        llm = get_llm()
        quiet = without_thinking(llm)
        self.assertEqual(quiet.extra_body["reasoning"], {"enabled": False})
        self.assertEqual(quiet.extra_body["models"], llm.extra_body["models"])
        self.assertNotIn("reasoning", llm.extra_body)  # the agent's model still thinks
        self.assertEqual((quiet.model_name, quiet.max_tokens), (llm.model_name, llm.max_tokens))

    def test_another_server_gets_no_openrouter_fields(self):
        # Gemini's OpenAI-compatible endpoint, or the load test's fake model.
        with mock.patch.dict(os.environ, {"LLM_BASE_URL": "https://generativelanguage.googleapis.com/v1beta/openai/"}):
            llm = get_llm(reasoning={"max_tokens": 200})
            self.assertFalse(llm.extra_body)
            self.assertIs(without_thinking(llm), llm)

    def test_a_test_fake_is_left_alone(self):
        fake = FakeMessagesListChatModel(responses=[])
        self.assertIs(without_thinking(fake), fake)


class AgentThinksTest(unittest.TestCase):
    def test_each_setting(self):
        from engine.tutoring.difficulty import agent_thinks

        self.assertTrue(agent_thinks("always", "easy"))
        self.assertFalse(agent_thinks("never", "hard"))
        self.assertFalse(agent_thinks("hard_only", "easy"))
        self.assertTrue(agent_thinks("hard_only", "hard"))
        self.assertTrue(agent_thinks("hard_only", None))  # no check ran: think, as before


class ScriptedStructured(FakeMessagesListChatModel):
    """Scripted replies for the agent; structured output answers the difficulty check with
    `level` and fails the input check (which then lets the message through)."""

    level: str = "easy"

    def bind_tools(self, tools, **kwargs):
        return self

    def with_structured_output(self, schema, **kwargs):
        from engine.tutoring.difficulty import Difficulty

        async def answer(_messages):
            if schema is Difficulty:
                return Difficulty(level=self.level, reason="scripted")
            raise ConnectionError("no input check in this test")
        return RunnableLambda(answer)


class DifficultyCheckTest(unittest.TestCase):
    def bot(self, thinking: str):
        from engine.bot_config import BotConfig

        return BotConfig(id="think_bot", name="t", description="t", system_prompt="t", tools=[],
                         thinking=thinking)

    def run_turn(self, bot, llm) -> dict:
        from langchain_core.messages import HumanMessage
        from langgraph.checkpoint.memory import InMemorySaver

        from engine.agent import guarded

        graph = guarded.build_graph(bot, [], llm, InMemorySaver())
        config = {"configurable": {"thread_id": "think_bot:t1"}}

        async def turn():
            await graph.ainvoke({"messages": [HumanMessage("kasr kia h")]}, config)
            return (await graph.aget_state(config)).values
        return asyncio.run(turn())

    def test_hard_only_records_the_checks_answer_for_the_turn(self):
        from langchain_core.messages import AIMessage

        for level in ("easy", "hard"):
            llm = ScriptedStructured(responses=[AIMessage("a fraction is part of a whole")], level=level)
            self.assertEqual(self.run_turn(self.bot("hard_only"), llm)["difficulty"], level)

    def test_other_settings_run_no_check(self):
        from langchain_core.messages import AIMessage

        llm = ScriptedStructured(responses=[AIMessage("a fraction is part of a whole")], level="easy")
        self.assertIsNone(self.run_turn(self.bot("always"), llm).get("difficulty"))

    def test_a_failed_check_means_hard(self):
        from engine.tutoring.difficulty import make_difficulty_check

        class Broken(ScriptedStructured):
            def with_structured_output(self, schema, **kwargs):
                async def fail(_messages):
                    raise TimeoutError()
                return RunnableLambda(fail)

        check = make_difficulty_check(Broken(responses=[]), self.bot("hard_only"))
        self.assertEqual(asyncio.run(check("x/4 = 3 ko solve kesy kren")), "hard")


if __name__ == "__main__":
    unittest.main()
