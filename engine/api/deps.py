"""Who is asking, and may they: sign-in, access to a bot and a conversation, rate limits,
quotas, the per-conversation lock and idempotency keys. Used by the routers in engine/api/routes/.

Authorization answers "not found" both for things that do not exist and for things that belong
to someone else, so nobody can probe which bots or conversations exist (engine/users/auth.py)."""

import asyncio
import logging
import os
import re
import time

from fastapi import Depends, HTTPException, Request

from engine.agent import guarded
from engine.api.idempotency import KeyInUse, KeyReused, request_hash
from engine.api.platform import BotEntry
from engine.bot_config import BotConfig
from engine.storage import shared
from engine.tutoring.profile import student_note
from engine.users.auth import AuthStore, User

log = logging.getLogger("api")

TURN_TIMEOUT_S = float(os.getenv("API_TURN_TIMEOUT", "120"))  # latency budget for one turn
# A conversation lock lasts this long unless its turn renews it (see conversation_lock).
LOCK_TTL_S = float(os.getenv("API_LOCK_TTL", "15"))
RATE_LIMIT = int(os.getenv("API_RATE_LIMIT", "10"))            # turns per student per minute (and burst)
BOT_RATE_LIMIT = int(os.getenv("API_BOT_RATE_LIMIT", "300"))    # turns per bot (a school's tutor) per minute
COOKIE_NAME = "session"
THREAD_PATTERN = re.compile(r"^[a-f0-9]{32}$")

IDEMPOTENCY_KEY = re.compile(r"^[A-Za-z0-9_\-:.]{8,128}$")


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


async def current_user(request: Request) -> User:
    user = await request.app.state.auth.user_for_session(request.cookies.get(COOKIE_NAME))
    if user is None:
        raise HTTPException(401, "Please sign in.")
    return user


async def admin_user(user: User = Depends(current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(403, "Only admins can do this.")
    return user


async def bot_for(request: Request, user: User, bot_id: str) -> BotEntry:
    """The bot, if this user may use it. Otherwise 404, the same as for a bot that does not exist."""
    auth = request.app.state.auth
    entry = request.app.state.platform.bots.get(bot_id)
    if entry is not None and await auth.can_use(user, bot_id):
        return entry
    if entry is not None:
        await auth.audit(user.username, "access.denied", bot_id=bot_id,
                         detail={"reason": "bot not granted"}, ip=client_ip(request))
    raise HTTPException(404, f"No bot '{bot_id}'")


async def own_thread(request: Request, user: User, bot_id: str, thread_id: str):
    """Only the user who started a conversation may read or continue it."""
    if not THREAD_PATTERN.fullmatch(thread_id):
        raise HTTPException(404, "No such conversation")
    owns = await request.app.state.auth.owns_thread(user, bot_id, thread_id)
    if owns:
        return
    if owns is False:  # it exists, but is someone else's (or another bot's)
        await request.app.state.auth.audit(user.username, "access.denied", bot_id=bot_id, thread_id=thread_id,
                                           detail={"reason": "not the owner"}, ip=client_ip(request))
    raise HTTPException(404, "No such conversation")


async def config_for(request: Request, user: User, entry: BotEntry, thread_id: str) -> dict:
    """The graph config for this user's turn. A research bot gets the sources this user may read,
    so its agents act with the user's permissions, never more (Step 14)."""
    config = guarded.turn_config(entry.config, thread_id)
    if entry.config.research:
        auth = request.app.state.auth
        allowed = [s for s in entry.config.research.sources if await auth.can_use(user, s)]
        config["configurable"] = {**config["configurable"], "allowed_sources": allowed}
    return config


async def student_input(auth: AuthStore, user: User, bot: BotConfig) -> dict:
    """Camillo Phase 2, Step 15f: the student's profile, read fresh every turn, for the context
    builder's "About the student" (engine/agent/context.py). Always set, even to "", so a profile that
    was removed or changed never lingers in the saved conversation. A research bot has no slot."""
    if bot.research:
        return {}
    return {"student": student_note(await auth.get_profile(user.username))}


async def rate_limit(request: Request, user: User, bot_id: str):
    # Two token buckets: the student's own, and the bot's (a school's tutor), so one
    # busy school can't use up the capacity every other school shares.
    wait = await request.app.state.limiter.take({f"student:{user.username}": (RATE_LIMIT, RATE_LIMIT),
                                                 f"bot:{bot_id}": (BOT_RATE_LIMIT, BOT_RATE_LIMIT)})
    if wait:
        raise HTTPException(429, "Too many messages; slow down.", headers={"Retry-After": str(wait)})


async def check_quota(request: Request, user: User, bot_id: str):
    problem = await request.app.state.auth.over_quota(user.username)
    if problem:
        await request.app.state.auth.audit(user.username, "quota.exceeded", bot_id=bot_id, ip=client_ip(request))
        raise HTTPException(429, problem)


async def conversation_lock(bot_id: str, thread_id: str):
    """One turn at a time per conversation, across every API copy (a lock in Redis).

    Two turns writing one conversation at once would interleave its checkpoints.
    Returns the function that frees the lock; raises 409 if another turn holds it.

    The lock lasts LOCK_TTL_S and is renewed every third of that while the turn
    runs. If this copy crashes, renewal stops and the conversation is free again
    within LOCK_TTL_S. (Until Phase 1, Step 9 the lock simply lasted as long as the
    longest turn, 3 minutes: after a crash, every student whose conversation was on
    that copy got 409s for up to 3 minutes.) Renewal itself stops after the longest
    a turn may take, so a lock whose release was missed can't live on forever.
    """
    name = f"thread:{bot_id}:{thread_id}"
    token = await shared.acquire_lock(name, LOCK_TTL_S)
    if token is None:
        raise HTTPException(409, "A reply in this conversation is still being written.")

    async def renew():
        deadline = time.monotonic() + TURN_TIMEOUT_S + 60
        while time.monotonic() < deadline:
            await asyncio.sleep(LOCK_TTL_S / 3)
            try:
                if not await shared.extend_lock(name, token, LOCK_TTL_S):
                    log.error("lost the lock on %s", name)
                    return
            except Exception as e:  # noqa: BLE001 - Redis away: try again next time
                log.warning("could not renew %s: %s", name, e)

    renewing = asyncio.create_task(renew())

    async def release():
        renewing.cancel()
        try:
            await shared.release_lock(name, token)
        except Exception as e:  # noqa: BLE001 - the lock still expires by itself
            log.error("could not release %s: %s", name, e)

    return release


async def claim_idempotency_key(request: Request, user: User, *request_parts) -> tuple[str | None, dict | None]:
    """(key, None): go ahead, this request owns the key (or has none). (key, stored): play it back."""
    key = request.headers.get("idempotency-key")
    if key is None:
        return None, None
    if not IDEMPOTENCY_KEY.match(key):
        raise HTTPException(400, "Idempotency-Key: 8-128 letters, digits, '-', '_', ':' or '.'.")
    try:
        return key, await request.app.state.idempotency.claim(user.username, key, request_hash(*request_parts))
    except KeyInUse:
        raise HTTPException(409, "This request is still being answered. Try again shortly.",
                            headers={"Retry-After": "5"}) from None
    except KeyReused:
        raise HTTPException(422, "This Idempotency-Key was already used for a different request.") from None
