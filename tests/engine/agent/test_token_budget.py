"""Camillo Phase 2, Step 13 - tokens per agent (course topics 13 and 10).

    python -m unittest tests.engine.agent.test_token_budget -v

No database or real model: a fake chat model that reports token usage, run inside a
small LangGraph graph, checks that each call's tokens land on the node that made it.
"""

import asyncio
import sys
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel  # noqa: E402
from langchain_core.messages import AIMessage, HumanMessage  # noqa: E402
from langchain_core.messages.utils import count_tokens_approximately  # noqa: E402
from langchain_core.outputs import ChatGeneration, LLMResult  # noqa: E402
from langchain_core.runnables import RunnableLambda  # noqa: E402
from langgraph.graph import END, START, MessagesState, StateGraph  # noqa: E402

from engine.agent.memory import make_compact  # noqa: E402
from engine.agent.token_usage import NodeUsage, prompt_tokens  # noqa: E402


def reply(text: str, tokens_in: int, tokens_out: int) -> AIMessage:
    return AIMessage(text, usage_metadata={"input_tokens": tokens_in, "output_tokens": tokens_out,
                                           "total_tokens": tokens_in + tokens_out})


class NodeUsageTest(unittest.TestCase):
    def test_tokens_land_on_the_node_that_called_the_model(self):
        model = FakeMessagesListChatModel(responses=[reply("ok", 50, 2), reply("answer", 900, 120)])
        graph = StateGraph(MessagesState)
        graph.add_node("guard_input", lambda s: {"messages": [model.invoke(s["messages"])]})
        graph.add_node("agent", lambda s: {"messages": [model.invoke(s["messages"])]})
        graph.add_edge(START, "guard_input")
        graph.add_edge("guard_input", "agent")
        graph.add_edge("agent", END)
        usage = NodeUsage()
        graph.compile().invoke({"messages": [HumanMessage("kasr kia h")]}, {"callbacks": [usage]})

        nodes = usage.summary()
        self.assertEqual(set(nodes), {"guard_input", "agent"})
        self.assertEqual((nodes["guard_input"]["input"], nodes["guard_input"]["output"]), (50, 2))
        self.assertEqual((nodes["agent"]["input"], nodes["agent"]["output"]), (900, 120))
        self.assertEqual(nodes["agent"]["calls"], 1)
        self.assertEqual(usage.total(), 50 + 2 + 900 + 120)

    def test_a_call_outside_a_graph_is_still_counted(self):
        usage = NodeUsage()
        FakeMessagesListChatModel(responses=[reply("hi", 10, 1)]).invoke("hello", {"callbacks": [usage]})
        self.assertEqual(usage.summary()["outside a graph"]["input"], 10)

    def test_a_reply_without_usage_counts_the_call_but_no_tokens(self):
        usage = NodeUsage()
        run = uuid.uuid4()
        usage.on_chat_model_start({}, [[]], run_id=run, metadata={"langgraph_node": "grade"})
        usage.on_llm_end(LLMResult(generations=[[ChatGeneration(message=AIMessage("x"))]]), run_id=run)
        self.assertEqual(usage.summary()["grade"], {"calls": 1, "input": 0, "output": 0, "reasoning": 0,
                                                    "seconds": usage.summary()["grade"]["seconds"]})

    def test_a_failed_call_is_forgotten(self):
        usage = NodeUsage()
        run = uuid.uuid4()
        usage.on_chat_model_start({}, [[]], run_id=run, metadata={"langgraph_node": "agent"})
        usage.on_llm_error(TimeoutError(), run_id=run)
        self.assertEqual(usage.summary(), {})
        self.assertEqual(usage.total(), 0)


def turn(question: str, answer: str, tokens_in: int, tokens_out: int) -> list:
    return [HumanMessage(question, id=uuid.uuid4().hex), reply(answer, tokens_in, tokens_out)]


class PromptTokensTest(unittest.TestCase):
    def test_uses_the_models_count_and_estimates_only_what_came_after(self):
        messages = turn("kasr kia h", "a fraction is...", 3000, 400) + [HumanMessage("x" * 200)]
        # 3000 + 400 counted; only the new question is estimated, at 2 characters per token.
        new_question = count_tokens_approximately(messages[-1:], chars_per_token=2)
        self.assertGreater(new_question, 100)  # 200 characters
        self.assertEqual(prompt_tokens(messages), 3000 + 400 + new_question)

    def test_the_latest_counted_reply_wins(self):
        messages = turn("q1", "a1", 2000, 300) + turn("q2", "a2", 5000, 350)
        self.assertEqual(prompt_tokens(messages), 5350)

    def test_without_any_count_everything_is_estimated_at_two_characters_per_token(self):
        messages = [HumanMessage("x" * 400), AIMessage("y" * 400)]
        self.assertEqual(prompt_tokens(messages), count_tokens_approximately(messages, chars_per_token=2))
        self.assertGreater(prompt_tokens(messages), count_tokens_approximately(messages) * 1.9)


class SummariseOnRealTokensTest(unittest.TestCase):
    def compact(self, messages: list, limit: int) -> dict:
        llm = FakeMessagesListChatModel(responses=[AIMessage("earlier: fractions")])
        return make_compact(llm, above_tokens=limit)({"messages": messages})

    def test_summarises_when_the_real_prompt_is_over_the_limit(self):
        # Short text, so characters / 4 would call it tiny; the model counted 9000.
        messages = turn("q1", "a1", 2000, 300) + turn("q2", "a2", 6000, 300) + turn("q3", "a3", 9000, 300)
        out = self.compact(messages + [HumanMessage("q4")], limit=8000)
        self.assertEqual(out["summary"], "earlier: fractions")
        self.assertEqual(len(out["messages"]), 4)  # the first two turns removed; the last two kept

    def test_leaves_the_conversation_alone_under_the_limit(self):
        messages = turn("q1", "a1", 2000, 300) + turn("q2", "a2", 3000, 300) + turn("q3", "a3", 4000, 300)
        self.assertEqual(self.compact(messages + [HumanMessage("q4")], limit=8000), {})

    def test_a_bot_cannot_set_a_limit_too_small_to_hold_one_turn(self):
        from pydantic import ValidationError

        from engine.bot_config import BotConfig

        with self.assertRaises(ValidationError):
            BotConfig(id="tiny_bot", name="t", description="t", system_prompt="t", tools=[],
                      summarise_above_tokens=500)


class ToolFreeFake(FakeMessagesListChatModel):
    """The agent and the summary come from the scripted replies; the input check has no
    classifier (it then lets every message through), and no tools are bound."""

    def bind_tools(self, tools, **kwargs):
        return self

    def with_structured_output(self, schema, **kwargs):
        def unavailable(_messages):
            raise ConnectionError("no classifier in this test")
        return RunnableLambda(unavailable)


class SummaryIsSavedTest(unittest.TestCase):
    def test_the_guarded_graph_saves_the_shorter_conversation_and_summarises_once(self):
        """Before Step 13 the summary ran inside the guarded assistant (a subgraph), and a
        subgraph's removals don't reach its parent: the saved history kept growing and the
        summary was redone on every turn."""
        from langgraph.checkpoint.memory import InMemorySaver

        from engine.agent import guarded as guarded_graph
        from engine.bot_config import BotConfig

        llm = ToolFreeFake(responses=[
            reply("a1", 2000, 300), reply("a2", 9000, 300),  # turn 2's prompt was 9000 tokens
            AIMessage("summary: q1 about fractions"),          # so turn 3 starts with a summary
            reply("a3", 3000, 300), reply("a4", 3500, 300)])   # and then the prompt is small again
        bot = BotConfig(id="budget_bot", name="t", description="t", system_prompt="t", tools=[],
                        summarise_above_tokens=8000)
        graph = guarded_graph.build_graph(bot, [], llm, InMemorySaver())
        config = {"configurable": {"thread_id": "budget_bot:t1"}}
        summarised = {}

        async def conversation():
            for q in ["q1", "q2", "q3", "q4"]:
                usage = NodeUsage()
                await graph.ainvoke({"messages": [HumanMessage(q)]}, {**config, "callbacks": [usage]})
                summarised[q] = "summarise" in usage.summary()
            return (await graph.aget_state(config)).values

        state = asyncio.run(conversation())
        self.assertEqual(summarised, {"q1": False, "q2": False, "q3": True, "q4": False})
        self.assertEqual(state["summary"], "summary: q1 about fractions")
        self.assertEqual([m.text for m in state["messages"]], ["q2", "a2", "q3", "a3", "q4", "a4"])


if __name__ == "__main__":
    unittest.main()
