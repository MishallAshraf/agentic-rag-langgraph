"""The HTTP API: the agent behind sign-in, streaming its replies over Server-Sent Events.

History: Step 11 (API and SSE), Step 13 (users, access, quotas, audit log), Step 15 (the bot
builder), Camillo Phase 1, Step 10 (/v1, idempotency keys, signed webhooks; course topic 9).

Where things are:
    app.py          startup, the app, CORS, the /v1 prefix, /health (this file)
    platform.py     the bots served and their compiled graphs
    deps.py         who is asking and may they: sign-in, access, limits, quotas, locks, idempotency
    streaming.py    one turn as events, and the student view (only checked answers)
    routes/         auth.py, chat.py, audit.py, builds.py, analysis.py: one router per area

Every route is served under /v1 (GET /v1/bots, ...). The same paths without
/v1 still work for now, for clients written before it, but answer with a
"Deprecation: true" header and a link to the /v1 path. A future, incompatible
change goes under /v2 while /v1 keeps working. /health stays unversioned.

POST .../threads and POST .../messages take an optional Idempotency-Key header
(8-128 letters, digits, - _ : .). Send a new random key with each new request and
the same key when resending one: a resend of a finished request gets the first
response back (with "Idempotent-Replayed: true") instead of running again. See
engine/api/idempotency.py. Webhooks to a school's server: engine/api/webhooks.py.

    POST /auth/login                               sign in -> session cookie
    POST /auth/logout                              sign out (the session is deleted on the server)
    GET  /auth/me                                  who am I, and today's usage
    GET  /health                                   is the server up (no sign-in needed)
    GET  /bots                                     the bots this user may use, public fields only
    GET  /bots/{bot}                               one bot (never its system prompt)
    GET  /bots/{bot}/threads                       this user's conversations with the bot
    POST /bots/{bot}/threads                       start a conversation -> thread_id
    GET  /bots/{bot}/threads/{thread}              its messages, and a pending approval if any
    POST /bots/{bot}/threads/{thread}/messages     send a message; the reply streams back (SSE)
    POST /bots/{bot}/threads/{thread}/approval     approve or reject a paused tool call (SSE)
    GET  /admin/audit                              latest audit events and the chain check (admins)
    POST /admin/builds                             upload documents and start building a bot (admins)
    GET  /admin/builds                             recent builds
    GET  /admin/builds/{build}                     one build: progress, and its proposal when ready
    GET  /admin/builds/{build}/events              its progress as it happens (SSE, resumable)
    POST /admin/builds/{build}/decision            approve (the bot is served at once) or reject
    GET  /admin/analysis[/{bot}]                   error analysis workspaces (admins)
    PUT  /admin/analysis/{bot}/labels|assignments/{trace}, POST .../taxonomy/approve

Why Server-Sent Events: an answer takes 5-30 s (guard, search, grading,
fact check). SSE keeps one HTTP response open and sends events as they
happen, so the user sees progress and the answer as it is written. It is
plain HTTP, one direction (server to browser), and reconnects by itself;
WebSockets would add a two-way channel this API does not need.

The events in a stream, and why a student sees only the checked answer: streaming.py.
Authorization answers "not found" both for things that do not exist and for
things that belong to someone else (deps.py, engine/users/auth.py).

    python -m engine.api.app          # http://127.0.0.1:8000, docs at /docs
"""

import asyncio
import json
import logging
import os
import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from engine.api import webhooks
from engine.api.deps import TURN_TIMEOUT_S
from engine.api.idempotency import IdempotencyStore
from engine.api.platform import Platform
from engine.api.routes import analysis, audit, auth, builds, chat
from engine.builder.service import BuildManager, BuildStore
from engine.storage import shared
from engine.storage.db import postgres_checkpointer
from engine.users.auth import AuthStore

log = logging.getLogger("api")

# Threads for the agents' synchronous tools (the document search). Python's default is
# min(32, CPU cores + 4): 6 on a 2-core machine, so one copy ran only 6 searches at once
# and the rest queued (measured in Camillo Phase 1, Step 9). 0 keeps Python's default.
TOOL_THREADS = int(os.getenv("API_TOOL_THREADS", "0"))
# Run queued bot builds inside this process too (Step 8). On by default so one command
# works on a laptop; off when separate workers run (python -m engine.builder.worker).
RUN_WORKER = os.getenv("API_RUN_WORKER", "1") == "1"
LOGIN_LIMIT = 5                                                # sign-in attempts per address and name per minute
CORS_ORIGINS = os.getenv("API_CORS_ORIGINS", "http://localhost:5173").split(",")  # Vite dev server


@asynccontextmanager
async def lifespan(app: FastAPI):
    from engine.llm import get_llm

    if TOOL_THREADS:
        from concurrent.futures import ThreadPoolExecutor
        asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(TOOL_THREADS, thread_name_prefix="tool"))
    app.state.auth = await AuthStore().open()
    try:
        async with postgres_checkpointer() as checkpointer:  # conversations (Camillo Phase 1, Step 4)
            app.state.platform = Platform(checkpointer, get_llm())
            app.state.platform.load_bots()
            # Shared by every API copy through Redis (Camillo Phase 1, Step 7).
            app.state.limiter = shared.RateLimiter()
            app.state.login_limiter = shared.FailureCounter(LOGIN_LIMIT, 60)
            app.state.builds = await make_build_manager(app.state.platform, app.state.auth.pool)
            # Idempotency keys (Step 10): a running claim older than the longest turn was abandoned.
            app.state.idempotency = IdempotencyStore(app.state.auth.pool, TURN_TIMEOUT_S + 60)
            removed = await app.state.idempotency.clean()
            if removed:
                log.info("deleted %d idempotency keys older than a day", removed)
            # Background tasks: serve bots other copies saved, and (unless a separate
            # worker process does it) run queued builds in this process.
            stop = asyncio.Event()
            tasks = [asyncio.create_task(serve_new_bots(app.state.platform, stop))]
            if RUN_WORKER:
                from engine.builder.worker import work, worker_name
                manager = app.state.builds
                tasks.append(asyncio.create_task(work(manager.store, lambda: manager.make_graph(),
                                                      worker_name() + ":api", stop)))
                tasks.append(asyncio.create_task(webhooks.deliver_loop(worker_name() + ":api", stop)))
            try:
                yield
            finally:
                stop.set()
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
    finally:
        await app.state.auth.close()


async def make_build_manager(platform: Platform, pool) -> BuildManager:
    from engine.builder.draft import BUILDER_MODEL, build_builder
    from engine.llm import get_llm

    def bot_exists(bot_id: str) -> bool:
        return bot_id in platform.bots

    # The builder pauses for review in the shared Postgres checkpointer, so this copy
    # can resume a graph a worker started (Camillo Phase 1, Step 8).
    manager = BuildManager(BuildStore(pool),
                           lambda: build_builder(get_llm(model=BUILDER_MODEL), platform.checkpointer),
                           bot_exists, platform.add_bot)
    removed = await manager.clean_orphans()
    if removed:
        log.info("deleted uploads of builds that will never finish: %s", ", ".join(removed))
    return manager


async def serve_new_bots(platform: Platform, stop: asyncio.Event) -> None:
    """When any copy saves a new bot, every copy starts serving it (Redis pub/sub)."""
    while not stop.is_set():
        listener = None
        try:
            listener = await shared.subscribe("bots")
            while not stop.is_set():
                message = await listener.get_message(timeout=1)
                if message:
                    bot_id = json.loads(message["data"]).get("saved")
                    if bot_id and bot_id not in platform.bots:
                        platform.add_bot(bot_id)
                        log.info("now serving %s, saved by another copy", bot_id)
        except Exception as e:  # noqa: BLE001 - Redis away: try again shortly
            log.warning("bot announcements unavailable: %s", e)
            await asyncio.sleep(2)
        finally:
            if listener is not None:
                await listener.aclose()


app = FastAPI(title="Agentic RAG bots", version="0.16.0", lifespan=lifespan)
# No allow_credentials: a cross-origin page can never send the session cookie.
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["GET", "POST"],
                   allow_headers=["Content-Type", "Idempotency-Key"])
# Every route except /health; mounted under /v1, and at the old paths, at the end of this file.
API_VERSION_PREFIX = "/v1"
UNVERSIONED = {"/health", "/docs", "/openapi.json", "/redoc"}


@app.middleware("http")
async def mark_unversioned_paths(request: Request, call_next):
    """The old paths without /v1 still work, but say so (Deprecation header, RFC 9745)."""
    response = await call_next(request)
    path = request.url.path
    if not path.startswith(API_VERSION_PREFIX + "/") and path not in UNVERSIONED:
        response.headers["Deprecation"] = "true"
        response.headers["Link"] = f'<{API_VERSION_PREFIX}{path}>; rel="successor-version"'
    return response

@app.get("/health")
async def health(request: Request):
    return {"status": "ok", "bots": len(request.app.state.platform.bots)}


# The routes, under /v1 and (deprecated, kept for older clients) at their old paths.
for area in (auth, chat, audit, builds, analysis):
    app.include_router(area.router, prefix=API_VERSION_PREFIX)
    app.include_router(area.router, include_in_schema=False)


if __name__ == "__main__":
    import uvicorn

    logging.basicConfig(level=logging.INFO)
    # Still localhost only: sessions travel in a cookie that needs HTTPS (API_COOKIE_SECURE=true)
    # before this may listen on a network.
    # On Windows, "none" makes uvicorn use the Selector loop engine.storage.db asks for (uvicorn's
    # own Windows default, Proactor, can't run psycopg in async mode). Linux keeps uvicorn's default.
    # Behind nginx (Phase 1, Step 9) every request comes from nginx's address; the
    # X-Forwarded-For header carries the student's, which the sign-in limiter needs.
    # It is believed only from the addresses in FORWARDED_ALLOW_IPS (nginx's), or anyone
    # could claim any address.
    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("API_PORT", "8000")),
                loop="none" if sys.platform == "win32" else "auto",
                proxy_headers=True, forwarded_allow_ips=os.getenv("FORWARDED_ALLOW_IPS", "127.0.0.1"))
