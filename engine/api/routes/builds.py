"""Building bots (admins): upload documents, follow the build, approve or reject the proposal.
The work runs in a queue worker (engine/builder/worker.py); see engine/builder/service.py."""

import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sse_starlette import EventSourceResponse, ServerSentEvent
from starlette.datastructures import UploadFile

from engine.api.deps import admin_user, client_ip
from engine.builder.service import MAX_FILE_BYTES, MAX_FILES, MAX_TOTAL_BYTES, BuildManager, UploadProblem, detail
from engine.users.auth import User

router = APIRouter()


class DecisionIn(BaseModel):
    decision: Literal["approve", "reject"]


async def build_for(request: Request, build_id: str) -> dict:
    row = await request.app.state.builds.store.get(build_id)
    if row is None:
        raise HTTPException(404, "No such build")
    return row


@router.post("/admin/builds", status_code=201)
async def start_build(request: Request, user: User = Depends(admin_user)):
    # The form is read here, after the admin check, so nobody else can make the server
    # store large uploads. The declared size is checked before a byte is read.
    builds: BuildManager = request.app.state.builds
    if int(request.headers.get("content-length") or 0) > MAX_TOTAL_BYTES + 2**20:
        raise HTTPException(413, f"The upload is larger than {MAX_TOTAL_BYTES // 2**20} MB.")
    async with request.form(max_files=MAX_FILES + 1, max_fields=10) as form:
        bot_id, use_case = str(form.get("bot_id") or "").strip(), str(form.get("use_case") or "")
        uploads = [f for f in form.getlist("files") if isinstance(f, UploadFile)]
        try:
            await builds.check_request(bot_id, use_case)
            # Read at most one byte over the limit: enough to know a file is too large.
            files = [(f.filename or "file", await f.read(MAX_FILE_BYTES + 1)) for f in uploads]
            folder, names = builds.store_files(bot_id, files)
        except UploadProblem as e:
            raise HTTPException(400, str(e)) from None
    # Queued for a worker (Step 8): several builds may wait; each worker runs one at a time.
    build = await builds.start(bot_id, use_case, folder, names, by=user.username)
    await request.app.state.auth.audit(user.username, "build.start", bot_id=bot_id, ip=client_ip(request),
                                       detail={"build": build["id"], "files": len(names),
                                               "bytes": sum(len(d) for _, d in files)})
    return build


@router.get("/admin/builds")
async def list_builds(request: Request, user: User = Depends(admin_user)):
    from engine.builder.service import _summary
    return [_summary(row) for row in await request.app.state.builds.store.recent()]


@router.get("/admin/builds/{build_id}")
async def get_build(request: Request, build_id: str, user: User = Depends(admin_user)):
    return await detail(request.app.state.builds.store, await build_for(request, build_id))


@router.get("/admin/builds/{build_id}/events")
async def build_events(request: Request, build_id: str, after: int = 0, user: User = Depends(admin_user)):
    await build_for(request, build_id)
    # EventSource reconnects by itself and sends the last id it saw: continue from there.
    last = request.headers.get("last-event-id")
    after = int(last) if last and last.isdigit() else max(after, 0)
    builds: BuildManager = request.app.state.builds

    async def events():
        async for e in builds.follow(build_id, after):
            yield ServerSentEvent(id=str(e["n"]), event="build", data=json.dumps(e, ensure_ascii=False))
        yield ServerSentEvent(event="end", data=json.dumps({"status": (await builds.store.get(build_id))["status"]}))

    return EventSourceResponse(events(), ping=15)


@router.post("/admin/builds/{build_id}/decision")
async def decide_build(request: Request, build_id: str, body: DecisionIn, user: User = Depends(admin_user)):
    row = await build_for(request, build_id)
    try:
        row = await request.app.state.builds.decide(build_id, body.decision)
    except UploadProblem as e:
        raise HTTPException(409, str(e)) from None
    await request.app.state.auth.audit(user.username, "build.decision", bot_id=row["bot_id"], ip=client_ip(request),
                                       detail={"build": build_id, "decision": body.decision,
                                               "result": row["status"]})
    return await detail(request.app.state.builds.store, row)
