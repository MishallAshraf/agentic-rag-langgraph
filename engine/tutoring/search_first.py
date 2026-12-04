"""Search as a workflow step (Camillo Phase 2, Step 15; course topic 39, context engineering).

A tutor searches its textbook for every question, so the model doesn't need to decide to.
Before Step 15 the agent's first call did only that: read the whole prompt, think, and ask for
the search tool with a query. With `search_first`, code makes that call itself, before the
agent's first call:

    start_turn -> search_first -> tools -> agent -> ...

The search still runs through the graph's tool node, so its output is marked as data like any
tool result, and the fact check sees it as a source. The agent can still search again.

The query: Step 12 found that Roman Urdu questions must be searched in English, the textbook's
language (25 of 30 pages found with the agent's English query, 13 with the raw question). For a
bot whose knowledge has a language, one small call without thinking writes the query in it,
from the student's last two messages so a follow-up ("aur iska example do") keeps its topic.
Without a language, the question itself is the query.
"""

import uuid

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from engine.llm import STRUCTURED_METHOD, without_thinking

SEARCH_TOOLS = ("search_knowledge", "search_course_material")
QUERY_WRITER_THINKS = False  # Step 15 (ADR 0039): thinking found no more pages (24 and 25 of 30 either way)

QUERY_PROMPT = """Write a search query to find the passages in {subject} that answer the student's latest message.
The query is 2 to 5 words naming the topic, like a textbook section title (for example "comparing decimals" or "adding fractions same denominator"). No numbers from the exercise, no extra detail.
The passages are in {language}: write the query in {language}, even when the student writes in another language such as Roman Urdu.
If the latest message follows up on the earlier one, name the earlier topic."""

ALREADY_SEARCHED = ("The textbook was searched for this message before you were called; the results are "
                    "above. Answer from them. Search again only if they don't cover the question.")


class SearchQuery(BaseModel):
    query: str = Field(description="A short search query in the language of the passages.")


def search_tool_name(tools: list) -> str | None:
    """The bot's textbook search tool, if it has one."""
    names = {t.name for t in tools}
    return next((n for n in SEARCH_TOOLS if n in names), None)


def make_query_writer(llm, knowledge, thinking: bool = QUERY_WRITER_THINKS):
    """question, earlier -> query. A failed call falls back to the question itself."""
    if llm is None or knowledge is None or not knowledge.language:
        return lambda question, earlier=None: question
    writer = (llm if thinking else without_thinking(llm)).with_structured_output(SearchQuery, method=STRUCTURED_METHOD)
    system = QUERY_PROMPT.format(subject=knowledge.subject or "the documents", language=knowledge.language)

    def write(question: str, earlier: str | None = None) -> str:
        text = f"Earlier message: {earlier}\nLatest message: {question}" if earlier else question
        try:
            return writer.invoke([SystemMessage(system), HumanMessage(text)]).query.strip() or question
        except Exception:  # the search still runs, with the student's own words
            return question
    return write


def search_call(tool_name: str, question: str, query: str) -> AIMessage:
    """The tool call the agent's first turn used to make, made by code."""
    return AIMessage(content="", tool_calls=[{
        "name": tool_name, "args": {"question": question, "query": query},
        "id": f"search_first_{uuid.uuid4().hex[:12]}", "type": "tool_call"}])
