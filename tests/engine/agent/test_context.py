"""Camillo Phase 2, Step 15d - the context builder (course topic 39).

    python -m unittest tests.engine.agent.test_context -v

No database or real model.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel  # noqa: E402
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage  # noqa: E402

from engine.agent.context import build_context, estimate  # noqa: E402
from engine.agent.memory import make_compact  # noqa: E402


def search_result(n: int, passage_chars: int) -> str:
    """Shaped like engine/search/graded.py's output, marked as data as in Step 9."""
    return (f'<tool_output tool="search_knowledge">\nSearch log:\n- searched "q{n}"\n\n'
            f"These passages answer the question.\n\n[1] Prealgebra 2e, page {100 + n}\n{'p' * passage_chars}\n\n"
            f"[2] Prealgebra 2e, page {200 + n}\n{'p' * passage_chars}\n</tool_output>")


def turn(n: int, passage_chars: int = 200) -> list:
    """A question, a search call, its passages and the answer citing them."""
    return [HumanMessage(f"question {n}", id=f"h{n}"),
            AIMessage("", id=f"c{n}", tool_calls=[{"name": "search_knowledge", "args": {"query": f"q{n}"},
                                                   "id": f"call{n}"}]),
            ToolMessage(search_result(n, passage_chars), tool_call_id=f"call{n}", name="search_knowledge",
                        id=f"t{n}"),
            AIMessage(f"answer {n} (Prealgebra 2e, page {100 + n})", id=f"a{n}")]


def conversation(turns: int, passage_chars: int = 200) -> list:
    messages = [m for n in range(1, turns) for m in turn(n, passage_chars)]
    return messages + turn(turns, passage_chars)[:3]  # this turn: question, search and passage, no answer yet


class BuildContextTest(unittest.TestCase):
    def test_without_a_budget_everything_goes_in_in_order(self):
        messages = conversation(3)
        ctx = build_context("You are a tutor.", messages, summary="earlier: fractions",
                            instructions=["You already searched."])
        texts = [m.text for m in ctx.messages]
        self.assertEqual(texts[0], "You are a tutor.")
        self.assertIn("earlier: fractions", texts[1])
        self.assertEqual(ctx.messages[2:-1], messages)
        self.assertEqual(texts[-1], "You already searched.")  # the turn's instructions come last
        self.assertEqual((ctx.left_out, ctx.earlier_turns_left_out), ([], 0))

    def test_the_budget_is_kept_by_leaving_out_the_oldest_turns(self):
        messages = conversation(6)
        full = build_context("You are a tutor.", messages)
        budget = full.tokens - 2 * estimate(turn(1)) + 10  # room for all but about two earlier turns
        ctx = build_context("You are a tutor.", messages, budget)
        self.assertLessEqual(ctx.tokens, budget)
        self.assertLessEqual(estimate(ctx.messages), budget)
        self.assertEqual(ctx.earlier_turns_left_out, 2)
        questions = [m.text for m in ctx.messages if isinstance(m, HumanMessage)]
        self.assertEqual(questions, ["question 3", "question 4", "question 5", "question 6"])

    def test_turns_go_in_whole_so_every_tool_call_keeps_its_result(self):
        ctx = build_context("t", conversation(6), 900)
        calls = {c["id"] for m in ctx.messages if isinstance(m, AIMessage) for c in m.tool_calls}
        results = {m.tool_call_id for m in ctx.messages if isinstance(m, ToolMessage)}
        self.assertEqual(calls, results)

    def test_the_system_prompt_and_this_turn_always_go_in(self):
        messages = conversation(4)
        ctx = build_context("You are a tutor.", messages, 1000, summary="s" * 4000, student="level: grade 6")
        self.assertEqual(ctx.messages[0].text, "You are a tutor.")
        self.assertEqual(ctx.messages[-3:], messages[-3:])  # this turn, even if it alone were over budget
        self.assertIn("summary", ctx.left_out)
        tiny = build_context("You are a tutor.", messages, 1000 // 10 * 10, student="x")
        self.assertEqual(tiny.messages[-3:], messages[-3:])

    def test_the_student_comes_before_the_summary_and_older_turns(self):
        messages = conversation(3)
        room = estimate([SystemMessage("t")]) + estimate(messages[-3:]) + estimate(
            [SystemMessage("About the student:\nlevel: grade 6, lesson: percents")]) + 5
        ctx = build_context("t", messages, room, summary="earlier: fractions",
                            student="level: grade 6, lesson: percents")
        self.assertIn("About the student", ctx.messages[1].text)
        self.assertEqual(set(ctx.parts), {"system prompt", "this turn", "student"})
        self.assertIn("summary", ctx.left_out)
        self.assertEqual(ctx.earlier_turns_left_out, 2)


class TrimOldPassagesTest(unittest.TestCase):
    """Step 15e: earlier turns' passages leave the prompt; their headings and the answers stay."""

    def test_earlier_passages_keep_only_their_headings(self):
        messages = conversation(5)
        ctx = build_context("t", messages, trim={"search_knowledge"})
        results = [m for m in ctx.messages if isinstance(m, ToolMessage)]
        for n, result in enumerate(results[:-1], start=1):
            self.assertNotIn("ppp", result.text)
            self.assertIn(f"[1] Prealgebra 2e, page {100 + n}", result.text)
            self.assertIn(f"[2] Prealgebra 2e, page {200 + n}", result.text)
            self.assertIn("Search again", result.text)
            self.assertTrue(result.text.startswith('<tool_output tool="search_knowledge">'))
        self.assertEqual(results[-1], messages[-1])  # this turn's passages are whole

    def test_answers_keep_their_citations_and_the_saved_messages_are_untouched(self):
        messages = conversation(5)
        before = [m.model_copy() for m in messages]
        ctx = build_context("t", messages, trim={"search_knowledge"})
        answers = [m.text for m in ctx.messages if isinstance(m, AIMessage) and m.text]
        self.assertEqual(answers, [f"answer {n} (Prealgebra 2e, page {100 + n})" for n in range(1, 5)])
        self.assertEqual(messages, before)

    def test_the_prompt_stops_growing_with_the_passages(self):
        # Real passages run to about a thousand characters each (illustrative size for this test).
        untrimmed = [build_context("t", conversation(n, 1000)).tokens for n in (2, 5)]
        trimmed = [build_context("t", conversation(n, 1000), trim={"search_knowledge"}).tokens for n in (2, 5)]
        self.assertLess(trimmed[1], untrimmed[1])
        self.assertLess(trimmed[1] - trimmed[0], (untrimmed[1] - untrimmed[0]) / 3)

    def test_other_tools_are_left_alone(self):
        messages = conversation(3)
        self.assertEqual(build_context("t", messages, trim={"read_page"}).messages[1:], messages)


class SummaryTakesLeftOutTurnsTest(unittest.TestCase):
    def test_turns_left_out_are_summarised_on_the_next_turn_even_under_the_limit(self):
        llm = FakeMessagesListChatModel(responses=[AIMessage("summary of turns 1-2")])
        compact = make_compact(llm, above_tokens=100_000)
        messages = conversation(4)
        self.assertEqual(compact({"messages": messages}), {})  # under the limit: nothing to do
        out = compact({"messages": messages, "earlier_turns_left_out": 1})
        self.assertEqual(out["summary"], "summary of turns 1-2")
        self.assertEqual(len(out["messages"]), 8)  # turns 1 and 2 removed; the last two kept


class AgentUsesTheBuilderTest(unittest.TestCase):
    def test_the_agent_sees_the_fitted_prompt_and_reports_what_it_left_out(self):
        import asyncio

        from langgraph.checkpoint.memory import InMemorySaver

        from engine.agent import fact_checked
        from engine.bot_config import BotConfig

        seen = []

        class Recording(FakeMessagesListChatModel):
            def bind_tools(self, tools, **kwargs):
                return self

            def invoke(self, messages, *args, **kwargs):
                seen.append(messages)
                return super().invoke(messages, *args, **kwargs)

        bot = BotConfig(id="ctx_bot", name="t", description="t", system_prompt="You are a tutor.", tools=[],
                        context_budget_tokens=1000)
        history = [m for n in range(1, 8) for m in turn(n)]
        graph = fact_checked.build_graph(bot, [], Recording(responses=[AIMessage("answer 8")]), InMemorySaver(),
                                        summarise=False)
        config = {"configurable": {"thread_id": "ctx_bot:t1"}}

        async def run():
            await graph.aupdate_state(config, {"messages": history})
            await graph.ainvoke({"messages": [HumanMessage("question 8")]}, config)
            return (await graph.aget_state(config)).values
        state = asyncio.run(run())
        self.assertLessEqual(estimate(seen[0]), 1000)
        self.assertEqual(seen[0][-1].text, "question 8")
        self.assertGreater(state["earlier_turns_left_out"], 0)
        self.assertEqual(len(state["messages"]), len(history) + 2)  # nothing removed from the saved conversation

    def test_a_bot_that_trims_sends_old_passages_as_headings(self):
        import asyncio

        from langgraph.checkpoint.memory import InMemorySaver

        from engine.agent import fact_checked
        from engine.bot_config import BotConfig

        seen = []

        class Recording(FakeMessagesListChatModel):
            def bind_tools(self, tools, **kwargs):
                return self

            def invoke(self, messages, *args, **kwargs):
                seen.append(messages)
                return super().invoke(messages, *args, **kwargs)

        bot = BotConfig(id="trim_bot", name="t", description="t", system_prompt="You are a tutor.", tools=[],
                        trim_old_passages=True)
        history = [m for n in range(1, 5) for m in turn(n)]
        graph = fact_checked.build_graph(bot, [], Recording(responses=[AIMessage("answer 5")]), InMemorySaver(),
                                        summarise=False)
        config = {"configurable": {"thread_id": "trim_bot:t1"}}

        async def run():
            await graph.aupdate_state(config, {"messages": history})
            await graph.ainvoke({"messages": [HumanMessage("question 5")]}, config)
            return (await graph.aget_state(config)).values
        state = asyncio.run(run())
        sent = [m.text for m in seen[0] if isinstance(m, ToolMessage)]
        self.assertTrue(sent and all("ppp" not in t and "page" in t for t in sent))
        saved = [m.text for m in state["messages"] if isinstance(m, ToolMessage)]
        self.assertTrue(all("ppp" in t for t in saved))  # the saved conversation keeps the passages


if __name__ == "__main__":
    unittest.main()
