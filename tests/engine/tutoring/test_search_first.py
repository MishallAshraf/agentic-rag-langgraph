"""Camillo Phase 2, Step 15 - search as a workflow step (course topic 39).

    python -m unittest tests.engine.tutoring.test_search_first -v

No database or real model: a fake search tool records what it was asked, and a scripted model
plays the query writer and the agent.
"""

import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel  # noqa: E402
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage  # noqa: E402
from langchain_core.runnables import RunnableLambda  # noqa: E402
from langchain_core.tools import StructuredTool  # noqa: E402
from langgraph.checkpoint.memory import InMemorySaver  # noqa: E402

from engine.tutoring.search_first import ALREADY_SEARCHED, SearchQuery, make_query_writer  # noqa: E402


class Scripted(FakeMessagesListChatModel):
    """Scripted agent replies; structured output plays the query writer."""

    prompts: list = []
    writer_inputs: list = []
    query: str = "fractions part of a whole"
    writer_fails: bool = False

    def bind_tools(self, tools, **kwargs):
        return self

    def with_structured_output(self, schema, **kwargs):
        def write(messages):
            self.writer_inputs.append(messages[-1].content)
            if self.writer_fails:
                raise TimeoutError()
            return SearchQuery(query=self.query)
        return RunnableLambda(write)

    def invoke(self, messages, *args, **kwargs):
        self.prompts.append(messages)
        return super().invoke(messages, *args, **kwargs)


def fake_search(calls: list) -> StructuredTool:
    def search(question: str, query: str) -> str:
        calls.append({"question": question, "query": query})
        return "[1] Prealgebra 2e, page 254\nA fraction represents part of a whole."
    return StructuredTool.from_function(func=search, name="search_knowledge", description="search")


def bot(search_first: bool, language: str | None = "English"):
    from engine.bot_config import BotConfig, Knowledge

    return BotConfig(id="first_bot", name="t", description="t", system_prompt="t", tools=["search_knowledge"],
                     knowledge=Knowledge(folder="camillo", collection="prealgebra", subject="Prealgebra 2e", language=language),
                     search_first=search_first)


def run(graph, questions: list[str]) -> dict:
    config = {"configurable": {"thread_id": "first_bot:t1"}}

    async def turns():
        for q in questions:
            await graph.ainvoke({"messages": [HumanMessage(q)]}, config)
        return (await graph.aget_state(config)).values
    return asyncio.run(turns())


class SearchFirstGraphTest(unittest.TestCase):
    def build(self, search_first: bool, replies: list, language: str | None = "English", **kw):
        from engine.agent import fact_checked

        calls = []
        llm = Scripted(responses=replies, prompts=[], writer_inputs=[], **kw)
        graph = fact_checked.build_graph(bot(search_first, language), [fake_search(calls)], llm, InMemorySaver())
        return graph, llm, calls

    def test_code_searches_before_the_agents_first_call(self):
        graph, llm, calls = self.build(True, [AIMessage("A fraction is part of a whole (page 254).")])
        state = run(graph, ["kasr kia hota h"])

        self.assertEqual(calls, [{"question": "kasr kia hota h", "query": "fractions part of a whole"}])
        self.assertEqual(len(llm.prompts), 1)  # the agent answered in one call
        first_prompt = llm.prompts[0]
        self.assertTrue(any(isinstance(m, ToolMessage) for m in first_prompt))  # it saw the passages
        self.assertEqual(first_prompt[-1].content, ALREADY_SEARCHED)
        self.assertEqual(state["messages"][-1].text, "A fraction is part of a whole (page 254).")

    def test_a_follow_up_query_is_written_with_the_earlier_message(self):
        graph, llm, calls = self.build(True, [AIMessage("a1"), AIMessage("a2")])
        run(graph, ["kasr kia hota h", "aur iska example do"])
        self.assertIn("Earlier message: kasr kia hota h", llm.writer_inputs[1])
        self.assertIn("Latest message: aur iska example do", llm.writer_inputs[1])
        self.assertEqual(len(calls), 2)

    def test_off_by_default_the_agent_decides(self):
        graph, llm, calls = self.build(False, [AIMessage("A fraction is part of a whole.")])
        run(graph, ["what is a fraction"])
        self.assertEqual(calls, [])
        self.assertNotIn(ALREADY_SEARCHED, [m.content for m in llm.prompts[0]])

    def test_a_failed_query_writer_searches_with_the_question(self):
        graph, _, calls = self.build(True, [AIMessage("ok")], writer_fails=True)
        run(graph, ["kasr kia hota h"])
        self.assertEqual(calls[0]["query"], "kasr kia hota h")


class QueryWriterTest(unittest.TestCase):
    def test_without_a_language_the_question_is_the_query_and_no_model_is_called(self):
        from engine.bot_config import Knowledge

        llm = Scripted(responses=[], prompts=[], writer_inputs=[])
        write = make_query_writer(llm, Knowledge(folder="camillo", collection="docs", subject="the handbook"))
        self.assertEqual(write("how do refunds work"), "how do refunds work")
        self.assertEqual(llm.writer_inputs, [])


if __name__ == "__main__":
    unittest.main()
