"""Step 7 - Agentic RAG: graded retrieval and a fact check on every answer.

New compared with Step 5:
  - the bot uses search_course_material, a tool that grades its own results
    and searches again when they don't answer the question (engine/search/graded.py)
  - a check_answer node verifies the final answer against the sources found
    in this turn. Unsupported answer -> it is removed, the agent gets the
    checker's feedback and answers once more.

    START --> start_turn --> agent --route--> tools / human_approval
                               ^  |
                               |  +--> check_answer --supported--> END
                               |            |
                               +-- revise --+

    python -m engine.agent.fact_checked                   # new conversation
    python -m engine.agent.fact_checked --thread abc123   # continue a conversation
    python -m engine.agent.fact_checked --graph           # print both graphs as Mermaid
"""

import argparse
import asyncio
import uuid
from typing import Annotated, NotRequired, TypedDict

from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    HumanMessage,
    RemoveMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.messages.utils import count_tokens_approximately
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode
from langgraph.types import Command, interrupt
from pydantic import BaseModel, Field

from engine.agent.approval import ask_human, print_update
from engine.agent.context import build_context
from engine.agent.memory import list_threads, make_compact, thread_config
from engine.bot_config import BotConfig, load_bot
from engine.llm import STRUCTURED_METHOD, without_thinking
from engine.search.graded import build_search_graph
from engine.search.tool_registry import load_tools
from engine.storage.db import postgres_checkpointer
from engine.tutoring.arithmetic import arithmetic_feedback, find_slips
from engine.tutoring.difficulty import agent_thinks
from engine.tutoring.search_first import ALREADY_SEARCHED, make_query_writer, search_call, search_tool_name

DEFAULT_BOT = "bots/study_assistant.yaml"
SOURCE_TOOLS = {"search_course_material", "search_knowledge", "search_documents", "read_page"}
MAX_REVISIONS = 1  # one retry after a failed fact check, then accept the answer

CHECKER_PROMPT = """You fact-check an assistant's answer before the user sees it.
You get the sources the assistant retrieved and its answer.
The answer is supported only if every factual claim in it appears in the sources and each page citation points to a source that contains the claim.
Saying that the material does not cover something is always allowed.
Ignore style; judge only the facts and citations."""


class Verdict(BaseModel):
    supported: bool = Field(description="True if every factual claim is backed by the sources.")
    problems: str = Field(description="If not supported: which claims are unsupported or wrongly cited. Otherwise empty.")


class State(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    summary: NotRequired[str]
    feedback: NotRequired[str]  # the checker's objections, shown to the agent once
    revisions: NotRequired[int]  # failed fact checks in the current turn
    difficulty: NotRequired[str]  # "easy" or "hard", set before the turn when the bot thinks only on hard ones
    # Step 15d (engine/agent/context.py): what the agent knows about the student (empty until Phase 4),
    # and how many earlier turns the last prompt left out to fit its budget (summarised next turn).
    student: NotRequired[str]
    earlier_turns_left_out: NotRequired[int]


def current_turn(messages):
    last_question = max(i for i, m in enumerate(messages) if isinstance(m, HumanMessage))
    return messages[last_question:]


def build_graph(bot: BotConfig, tools: list, llm, checkpointer, tool_node=None, summarise=True, checker_llm=None):
    # checker_llm: the fact check's model when it differs from the agent's (Step 14c).
    # tool_node: Step 9 passes a ToolNode that marks tool output as data.
    # summarise=False: the parent graph summarises (Step 9). Messages a subgraph removes are not
    # removed from its parent's state, so summarising in here never shortened the saved conversation.
    llm_with_tools = llm.bind_tools(tools) if llm is not None else None
    # Step 14: the same model without reasoning, for turns the bot's thinking setting skips.
    quick_with_tools = without_thinking(llm).bind_tools(tools) if llm is not None else None
    checker_llm = checker_llm or llm
    checker = checker_llm.with_structured_output(Verdict, method=STRUCTURED_METHOD) if checker_llm else None
    compact = make_compact(llm, bot.summarise_above_tokens)
    needs_approval = set(bot.approval_required)
    # Camillo Phase 2, Step 15: code searches before the agent's first call (engine/tutoring/search_first.py).
    first_search_tool = search_tool_name(tools) if bot.search_first else None
    write_query = make_query_writer(checker_llm, bot.knowledge)

    def start_turn(state: State):
        # Compact long histories (Step 5) and reset the per-turn revision budget.
        return {**(compact(state) if summarise else {}), "revisions": 0, "feedback": ""}

    def search_first(state: State):
        humans = [m for m in state["messages"] if isinstance(m, HumanMessage)]
        question = humans[-1].text
        earlier = humans[-2].text if len(humans) > 1 else None
        return {"messages": [search_call(first_search_tool, question, write_query(question, earlier))]}

    def agent(state: State):
        searched_first = any(isinstance(m, AIMessage) and any(c["id"].startswith("search_first_") for c in m.tool_calls)
                             for m in current_turn(state["messages"]))
        instructions = [ALREADY_SEARCHED if searched_first else ""]
        if state.get("feedback"):
            instructions.append(
                "Your previous answer failed a fact check:\n" + state["feedback"]
                + "\nAnswer again using only the sources above. Remove or correct the "
                "unsupported claims and wrong sums; search again if you need to. The user never saw "
                "that answer (Step 16): write the answer fresh, and don't mention a previous answer, "
                "a mistake or a check.")
        # Step 15d: the prompt is built in one place, fitted to the bot's budget (engine/agent/context.py).
        context = build_context(bot.system_prompt, state["messages"], bot.context_budget_tokens,
                                summary=state.get("summary"), student=state.get("student"),
                                instructions=instructions,
                                trim=SOURCE_TOOLS if bot.trim_old_passages else frozenset())
        model = llm_with_tools if agent_thinks(bot.thinking, state.get("difficulty")) else quick_with_tools
        return {"messages": [model.invoke(context.messages)], "feedback": "",
                "earlier_turns_left_out": context.earlier_turns_left_out}

    def route(state: State):
        messages = state["messages"]
        calls = messages[-1].tool_calls
        if calls:
            if any(c["name"] in needs_approval for c in calls):
                return "human_approval"
            return "tools"
        used_sources = any(isinstance(m, ToolMessage) and m.name in SOURCE_TOOLS
                           for m in current_turn(messages))
        # Step 15a: a wrong sum is caught even in an answer that searched nothing.
        if (bot.verify_answers and state.get("revisions", 0) < MAX_REVISIONS
                and (used_sources or find_slips(messages[-1].text))):
            return "check_answer"
        return END

    def check_answer(state: State):
        turn = current_turn(state["messages"])
        answer = turn[-1]
        sources = "\n\n".join(m.text for m in turn if isinstance(m, ToolMessage) and m.name in SOURCE_TOOLS)
        # Step 15a: sums first. The model check compares claims with the passages but doesn't
        # redo arithmetic (Step 14); this is exact, and a slip found here saves the model call.
        slips = find_slips(answer.text)
        if slips:
            problems = arithmetic_feedback(slips)
        elif not sources:  # sent here for a sum that turned out fine; nothing to fact-check
            return Command(goto=END, update={"feedback": ""})
        else:
            verdict = checker.invoke([
                SystemMessage(CHECKER_PROMPT),
                HumanMessage(f"Sources:\n{sources}\n\nAnswer to check:\n{answer.text}"),
            ])
            if verdict.supported:
                return Command(goto=END, update={"feedback": ""})
            problems = verdict.problems
        # Remove the failed answer so it never reaches the user or the history.
        return Command(goto="agent", update={
            "messages": [RemoveMessage(id=answer.id)],
            "feedback": problems,
            "revisions": state.get("revisions", 0) + 1,
        })

    def human_approval(state: State):
        calls = state["messages"][-1].tool_calls
        decision = interrupt({"tool_calls": [c for c in calls if c["name"] in needs_approval]})
        if decision == "approve":
            return Command(goto="tools")
        rejections = [ToolMessage(content="The user rejected this tool call.", tool_call_id=c["id"])
                      for c in calls]
        return Command(goto="agent", update={"messages": rejections})

    builder = StateGraph(State)
    builder.add_node("start_turn", start_turn)
    builder.add_node("agent", agent)
    builder.add_node("tools", tool_node or ToolNode(tools))
    builder.add_node("human_approval", human_approval, destinations=("tools", "agent"))
    builder.add_node("check_answer", check_answer, destinations=("agent", END))
    builder.add_edge(START, "start_turn")
    if first_search_tool:
        builder.add_node("search_first", search_first)
        builder.add_edge("start_turn", "search_first")
        builder.add_edge("search_first", "tools")
    else:
        builder.add_edge("start_turn", "agent")
    builder.add_conditional_edges("agent", route, ["tools", "human_approval", "check_answer", END])
    builder.add_edge("tools", "agent")
    return builder.compile(checkpointer=checkpointer)


async def drive(graph, graph_input, config):
    while True:
        interrupted = None
        async for update in graph.astream(graph_input, config, stream_mode="updates"):
            for node, data in update.items():
                if node == "__interrupt__":
                    interrupted = data[0].value
                elif node == "start_turn":
                    if data and data.get("messages"):
                        print(f"  [compact: summarised and removed {len(data['messages'])} older messages]")
                elif node == "check_answer":
                    if data.get("feedback"):
                        print(f"  [check_answer: NOT supported, answer removed]\n    {data['feedback']}")
                    else:
                        print("  [check_answer: supported]")
                else:
                    print_update(node, data)
        if interrupted is None:
            return
        graph_input = Command(resume=ask_human(interrupted))


async def print_answer(graph, config):
    state = (await graph.aget_state(config)).values
    messages = state["messages"]
    print(f"\nAI: {messages[-1].text}")
    print(f"  [memory: {len(messages)} messages, ~{count_tokens_approximately(messages)} tokens"
          f"{', plus a summary' if state.get('summary') else ''}]")


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bot", default=DEFAULT_BOT)
    parser.add_argument("--thread", help="continue this conversation")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--graph", action="store_true")
    args = parser.parse_args()

    bot = load_bot(args.bot)
    async with postgres_checkpointer() as checkpointer:
        if args.list:
            await list_threads(checkpointer, bot)
            return
        tools = await load_tools(bot.tools, bot)
        if args.graph:
            print("%% Agent graph")
            print(build_graph(bot, tools, None, checkpointer).get_graph().draw_mermaid())
            print("%% search_course_material subgraph")
            print(build_search_graph(None).get_graph().draw_mermaid())
            return

        from engine.llm import get_llm

        graph = build_graph(bot, tools, get_llm(), checkpointer)
        thread = args.thread or uuid.uuid4().hex[:6]
        config = thread_config(bot, thread)
        print(f"{bot.name}  (conversation {thread}; resume with --thread {thread})")
        print(bot.welcome if not args.thread else "")
        print("(blank line to quit)")
        try:
            while True:
                text = input("\nYou: ").strip()
                if not text:
                    break
                await drive(graph, {"messages": [HumanMessage(text)]}, config)
                await print_answer(graph, config)
        except (EOFError, KeyboardInterrupt):
            print(f"\nStopped. Resume with --thread {thread}")


if __name__ == "__main__":
    asyncio.run(main())
