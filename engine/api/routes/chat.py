"""Bots and conversations: list the bots a user may use, start and read conversations, send a
message (the reply streams back as Server-Sent Events) and answer a paused tool call."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.types import Command
from pydantic import BaseModel, Field
from sse_starlette import EventSourceResponse

from engine.api.deps import (
    bot_for,
    check_quota,
    claim_idempotency_key,
    client_ip,
    config_for,
    conversation_lock,
    current_user,
    own_thread,
    rate_limit,
    student_input,
)
from engine.api.streaming import (
    for_students,
    pending_approval,
    remember_reply,
    replay_reply,
    sources_in,
    stream_turn,
    turn_recorder,
)
from engine.bot_config import Theme
from engine.users.auth import User

MAX_MESSAGE_CHARS = 4000

router = APIRouter()


class BotPublic(BaseModel):
    """What a client may know about a bot. The system prompt and tool setup stay on the server."""
    id: str
    name: str
    description: str
    welcome: str
    suggested_questions: list[str]
    topics: list[str]
    theme: Theme



class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)


class ApprovalIn(BaseModel):
    decision: Literal["approve", "reject"]



class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    text: str
    sources: list[str] = []  # for an answer: what its turn retrieved


class ThreadOut(BaseModel):
    thread_id: str
    messages: list[ChatMessage]
    pending_approval: dict | None = None


@router.get("/bots", response_model=list[BotPublic])
async def list_bots(request: Request, user: User = Depends(current_user)):
    auth = request.app.state.auth
    return [BotPublic(**e.config.model_dump()) for bot_id, e in request.app.state.platform.bots.items()
            if await auth.can_use(user, bot_id)]


@router.get("/bots/{bot_id}", response_model=BotPublic)
async def get_bot_info(request: Request, bot_id: str, user: User = Depends(current_user)):
    return BotPublic(**(await bot_for(request, user, bot_id)).config.model_dump())


@router.get("/bots/{bot_id}/threads")
async def list_threads(request: Request, bot_id: str, user: User = Depends(current_user)):
    await bot_for(request, user, bot_id)
    return await request.app.state.auth.threads_for(user.username, bot_id)


@router.post("/bots/{bot_id}/threads", status_code=201)
async def new_thread(request: Request, response: Response, bot_id: str, user: User = Depends(current_user)):
    entry = await bot_for(request, user, bot_id)
    key, stored = await claim_idempotency_key(request, user, "new_thread", bot_id)
    if stored is not None:  # a resend: the conversation already exists
        response.headers["Idempotent-Replayed"] = "true"
        return stored
    try:
        thread_id = uuid.uuid4().hex
        await request.app.state.auth.add_thread(thread_id, bot_id, user.username)
    except BaseException:
        if key:
            await request.app.state.idempotency.release(user.username, key)
        raise
    result = {"thread_id": thread_id, "welcome": entry.config.welcome}
    if key:
        await request.app.state.idempotency.finish(user.username, key, result)
    return result


@router.get("/bots/{bot_id}/threads/{thread_id}", response_model=ThreadOut)
async def get_thread(request: Request, bot_id: str, thread_id: str, user: User = Depends(current_user)):
    entry = await bot_for(request, user, bot_id)
    await own_thread(request, user, bot_id, thread_id)
    graph = await request.app.state.platform.graph_for(entry, user)
    config = await config_for(request, user, entry, thread_id)
    state = (await graph.aget_state(config)).values
    messages, turn = [], []  # turn: the tool results since the last user message
    for m in state.get("messages", []):
        if isinstance(m, HumanMessage):
            messages.append(ChatMessage(role="user", text=m.text))
            turn = []
        elif isinstance(m, ToolMessage):
            turn.append(m)
        elif isinstance(m, AIMessage) and not m.tool_calls and m.text:
            messages.append(ChatMessage(role="assistant", text=m.text, sources=sources_in(turn + [m])))
    return ThreadOut(thread_id=thread_id, messages=messages,
                     pending_approval=await pending_approval(graph, config))


@router.post("/bots/{bot_id}/threads/{thread_id}/messages")
async def send_message(request: Request, bot_id: str, thread_id: str, body: MessageIn,
                       user: User = Depends(current_user)):
    entry, platform, auth = await bot_for(request, user, bot_id), request.app.state.platform, request.app.state.auth
    await own_thread(request, user, bot_id, thread_id)
    # A resend of a message that was already answered gets the same answer back, and is
    # not run, charged or added to the conversation again (Step 10).
    key, stored = await claim_idempotency_key(request, user, "message", bot_id, thread_id, body.text)
    if stored is not None:
        return EventSourceResponse(replay_reply(stored), headers={"Idempotent-Replayed": "true"})
    try:
        await rate_limit(request, user, bot_id)
        await check_quota(request, user, bot_id)
        graph = await platform.graph_for(entry, user)
        config = await config_for(request, user, entry, thread_id)
        release = await conversation_lock(bot_id, thread_id)
    except BaseException:
        if key:
            await request.app.state.idempotency.release(user.username, key)
        raise
    try:
        if await pending_approval(graph, config):
            raise HTTPException(409, "This conversation is waiting for an approval decision.")
        # Counted when it starts, in one conditional write, so parallel conversations
        # cannot overrun the turn quota (check_quota above is only the early, cheap check).
        problem = await auth.reserve_turn(user.username)
        if problem:
            await auth.audit(user.username, "quota.exceeded", bot_id=bot_id, ip=client_ip(request))
            raise HTTPException(429, problem)
    except BaseException:
        await release()
        if key:
            await request.app.state.idempotency.release(user.username, key)
        raise
    await auth.audit(user.username, "turn.start", bot_id=bot_id, thread_id=thread_id, ip=client_ip(request),
                     detail={"chars": len(body.text)})
    graph_input = {"messages": [HumanMessage(body.text)], **await student_input(auth, user, entry.config)}
    on_end = turn_recorder(request, user, graph, config, bot_id, thread_id)
    stream = stream_turn(graph, config, graph_input, release, on_end)
    if not user.is_admin:  # Step 16: a student sees only checked answers
        stream = for_students(stream)
    if key:
        stream = remember_reply(stream, request.app.state.idempotency, user.username, key)
    return EventSourceResponse(stream, ping=15)


@router.post("/bots/{bot_id}/threads/{thread_id}/approval")
async def send_approval(request: Request, bot_id: str, thread_id: str, body: ApprovalIn,
                        user: User = Depends(current_user)):
    entry, platform, auth = await bot_for(request, user, bot_id), request.app.state.platform, request.app.state.auth
    await own_thread(request, user, bot_id, thread_id)
    await rate_limit(request, user, bot_id)
    graph = await platform.graph_for(entry, user)
    config = await config_for(request, user, entry, thread_id)
    release = await conversation_lock(bot_id, thread_id)
    waiting = await pending_approval(graph, config)
    if not waiting:
        await release()
        raise HTTPException(409, "Nothing in this conversation is waiting for approval.")
    # Who approved what: the tools and the decision (the arguments are the user's own data).
    await auth.audit(user.username, "approval.decision", bot_id=bot_id, thread_id=thread_id,
                     ip=client_ip(request), detail={"decision": body.decision,
                                                    "tools": [c["name"] for c in waiting["tool_calls"]]})
    on_end = turn_recorder(request, user, graph, config, bot_id, thread_id)
    stream = stream_turn(graph, config, Command(resume=body.decision), release, on_end)
    return EventSourceResponse(stream if user.is_admin else for_students(stream), ping=15)
