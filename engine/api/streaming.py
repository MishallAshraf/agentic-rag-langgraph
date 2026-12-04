"""Streaming one turn as Server-Sent Events, and what a student may see of it.

Events in a stream, in order:
    status    {"stage": ...}                 received, guard verdict, tool calls, fact check
    token     {"message_id", "text"}         part of the answer as the model writes it
    approval  {"tool_calls": [...]}          the turn paused; POST .../approval to continue
    error     {"type"}                       the turn failed; the conversation was repaired
    done      {"answer", "sources", ...}     the final answer: this, not the tokens, is authoritative

Tokens are a preview. The fact check can reject a draft after it was streamed; the next draft then
streams under a new message_id, and "done" carries the answer that was actually kept. A student sees
neither tokens nor steps (for_students, Camillo Phase 2, Step 16)."""

import asyncio
import json
import logging
import re

from fastapi import Request
from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage
from sse_starlette import ServerSentEvent

from engine.agent import guarded
from engine.agent.fact_checked import SOURCE_TOOLS, current_turn
from engine.agent.token_usage import NodeUsage
from engine.api import webhooks
from engine.api.deps import TURN_TIMEOUT_S, client_ip
from engine.api.idempotency import IdempotencyStore
from engine.users.auth import User

log = logging.getLogger("api")

SOURCE_PATTERN = re.compile(r"^\[\d+\] (.+)$", re.MULTILINE)  # "[1] file, page 4" in search results
ANSWER_NODES = {"agent", "write"}  # nodes whose model output is the answer (Step 7 agent, Step 14 writer)


async def pending_approval(graph, config) -> dict | None:
    snapshot = await graph.aget_state(config, subgraphs=True)
    interrupts = list(snapshot.interrupts) + [i for t in snapshot.tasks for i in t.interrupts]
    return interrupts[0].value if interrupts else None


def sources_in(messages) -> list[str]:
    found = {s.strip() for m in messages if isinstance(m, ToolMessage) and m.name in SOURCE_TOOLS
             for s in SOURCE_PATTERN.findall(m.text)}
    # A research answer carries its sources itself (Step 14: the writer never calls tools).
    for m in messages:
        if isinstance(m, AIMessage):
            found.update(m.response_metadata.get("sources", []))
    return sorted(found)


def event(name: str, data: dict) -> ServerSentEvent:
    return ServerSentEvent(event=name, data=json.dumps(data, ensure_ascii=False))


def describe(node: str, update) -> list[ServerSentEvent]:
    """Turn a graph step into progress events. Internal details (prompts, raw tool output) stay out."""
    update = update or {}
    if node == "guard_input" and update.get("guard"):
        return [event("status", {"stage": "guard", "result": update["guard"].split(":")[0]})]
    if node in ("start_turn", "summarise") and update.get("messages"):
        return [event("status", {"stage": "compact", "removed": len(update["messages"])})]
    if node == "agent":
        last = (update.get("messages") or [None])[-1]
        if isinstance(last, AIMessage) and last.tool_calls:
            return [event("status", {"stage": "tool_call", "name": c["name"], "args": c["args"]})
                    for c in last.tool_calls]
    if node == "tools":
        return [event("status", {"stage": "tool_result", "name": m.name})
                for m in update.get("messages", []) if isinstance(m, ToolMessage)]
    if node == "check_answer":
        return [event("status", {"stage": "fact_check",
                                 "result": "revising" if update.get("feedback") else "supported"})]
    if node == "guard_output" and update.get("guard"):
        return [event("status", {"stage": "output_guard", "result": "blocked"})]
    # Step 14: the research team
    if node == "plan" and update.get("tasks"):
        return [event("status", {"stage": "plan", "tasks": [{"question": t["question"], "source": t["source_name"]}
                                                            for t in update["tasks"]]})]
    if node == "research" and update.get("findings"):
        f = update["findings"][0]
        return [event("status", {"stage": "research", "question": f["question"], "source": f["source_name"],
                                 "found": f["answered"]})]
    if node == "review" and "rounds" in update:
        result = "more_research" if update.get("tasks") else "rewrite" if "feedback" in update else "approved"
        return [event("status", {"stage": "review", "result": result})]
    return []


async def final_event(graph, config) -> ServerSentEvent:
    state = (await graph.aget_state(config)).values
    turn = current_turn(state["messages"])
    answer = next((m.text for m in reversed(turn) if isinstance(m, AIMessage) and not m.tool_calls), "")
    sources = sources_in(turn)
    return event("done", {"answer": answer, "sources": sources,
                          "guard": (state.get("guard") or "ok").split(":")[0]})


async def stream_turn(graph, config, graph_input, release, on_end):
    """Run one turn (or the rest of a paused one) and yield its events.

    The caller holds the conversation's lock; release() frees it when the turn
    ends. on_end(tokens, result, nodes) runs however the turn ends, to record usage and audit it.
    """
    usage = NodeUsage()  # tokens of every model call in the turn, per graph node (Camillo Step 13)
    config = {**config, "callbacks": [usage]}
    result = "done"
    try:
        try:
            # Sent at once: the input check alone takes 1-7 s, and silence feels like a hang.
            yield event("status", {"stage": "received"})
            interrupted = None
            try:
                async with asyncio.timeout(TURN_TIMEOUT_S):
                    async for _ns, mode, data in graph.astream(graph_input, config, subgraphs=True,
                                                               stream_mode=["updates", "messages"]):
                        if mode == "messages":
                            chunk, meta = data
                            # Only the answering model; not the guard, grader or fact checker.
                            if meta.get("langgraph_node") in ANSWER_NODES and isinstance(chunk, AIMessageChunk) \
                                    and chunk.text:
                                yield event("token", {"message_id": chunk.id, "text": chunk.text})
                            continue
                        for node, update in data.items():
                            if node == "__interrupt__":
                                interrupted = update[0].value
                            else:
                                for e in describe(node, update):
                                    yield e
            except asyncio.CancelledError:
                # The client went away mid-turn. Leave the conversation valid, then stop.
                result = "cancelled"
                await asyncio.shield(guarded.recover(graph, config, ConnectionAbortedError("client left")))
                raise
            except Exception as e:  # noqa: BLE001 - timeout, model down, step limit: repair and report
                log.warning("turn failed: %s: %s", type(e).__name__, e)
                result = f"error: {type(e).__name__}"
                await guarded.recover(graph, config, e)
                yield event("error", {"type": type(e).__name__})
            if interrupted is not None:
                result = "approval"
                yield event("approval", {"tool_calls": [{"id": c["id"], "name": c["name"], "args": c["args"]}
                                                        for c in interrupted["tool_calls"]]})
                return
            yield await final_event(graph, config)
        finally:
            try:
                await asyncio.shield(on_end(usage.total(), result, usage.summary()))
            except Exception as e:  # noqa: BLE001 - bookkeeping must never break the reply
                log.error("could not record the turn: %s", e)
    finally:
        await asyncio.shield(release())



async def remember_reply(stream, store: IdempotencyStore, username: str, key: str):
    """Pass a turn's events on, and store its final event under the key; if it fails, give the key back."""
    last, finished = None, False
    try:
        async for e in stream:
            last = e
            yield e
        finished = True
    finally:
        if finished and last is not None and last.event in ("done", "approval"):
            await asyncio.shield(store.finish(username, key, {"event": last.event, "data": last.data}))
        else:
            await asyncio.shield(store.release(username, key))


async def replay_reply(stored: dict):
    yield event("status", {"stage": "received"})
    yield ServerSentEvent(event=stored["event"], data=stored["data"])


# Camillo Phase 2, Step 16: nothing unchecked on screen. The draft streams token by token before the
# fact check and the hint check have read it, and the steps show the agent's searches. A student
# sees neither: only that the message arrived, two progress events with no content, and the final
# answer once every check has passed. Admins trying a bot still see everything.
_STUDENT_PROGRESS = {"tool_call": "working", "tool_result": "working", "compact": "working", "guard": "working",
                     "plan": "working", "research": "working", "review": "checking",
                     "fact_check": "checking", "output_guard": "checking"}
_STUDENT_EVENTS = {"done", "error", "approval"}  # passed as they are


async def for_students(stream):
    """Only checked text and contentless progress from a turn's events. Anything not listed here,
    including an event added later, is held back (deny by default)."""
    shown = set()
    async for e in stream:
        if e.event in _STUDENT_EVENTS:
            yield e
        elif e.event == "status":
            stage = json.loads(e.data).get("stage")
            progress = "received" if stage == "received" else _STUDENT_PROGRESS.get(stage)
            if progress and progress not in shown:
                shown.add(progress)
                yield event("status", {"stage": progress})


def turn_recorder(request: Request, user: User, graph, config, bot_id: str, thread_id: str):
    auth = request.app.state.auth

    async def on_end(tokens: int, result: str, nodes: dict | None = None):
        state = (await graph.aget_state(config)).values
        guard = (state.get("guard") or "ok").split(":")[0]
        await auth.add_usage(user.username, turns=0, tokens=tokens)
        # Who, what and how much; never the message text.
        await auth.audit(user.username, "turn.end", bot_id=bot_id, thread_id=thread_id, ip=client_ip(request),
                         detail={"result": result, "tokens": tokens, "guard": guard, "nodes": nodes or {}})
        if guard == "crisis":  # the school's counsellor system hears of it at once (ids only)
            await webhooks.emit("conversation.flagged", {"bot_id": bot_id, "thread_id": thread_id,
                                                         "username": user.username, "reason": "crisis"})

    return on_end
