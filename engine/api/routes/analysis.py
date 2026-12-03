"""Error analysis (admins): a domain expert labels a bot's conversations and approves the failure
taxonomy here; the LLM steps run from engine/quality/analysis.py."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from engine.api.deps import admin_user, client_ip
from engine.quality import analysis
from engine.users.auth import User

router = APIRouter()


class LabelIn(BaseModel):
    verdict: Literal["pass", "fail"]
    note: str = Field("", max_length=analysis.MAX_NOTE)
    first_failure: Literal[analysis.STEPS] | None = None


class ModesIn(BaseModel):
    modes: list[str] = Field(default_factory=list, max_length=10)


def workspace_for(bot_id: str) -> analysis.Workspace:
    try:
        ws = analysis.Workspace(bot_id)
    except ValueError:
        raise HTTPException(404, "No analysis for this bot") from None
    if not ws.exists():
        raise HTTPException(404, "No analysis for this bot")
    return ws


@router.get("/admin/analysis")
async def list_analyses(user: User = Depends(admin_user)):
    return [ws.summary() for ws in analysis.workspaces()]


@router.get("/admin/analysis/{bot_id}")
async def get_analysis(bot_id: str, user: User = Depends(admin_user)):
    return workspace_for(bot_id).detail()


@router.put("/admin/analysis/{bot_id}/labels/{trace_id}")
async def save_label(request: Request, bot_id: str, trace_id: str, body: LabelIn, user: User = Depends(admin_user)):
    ws = workspace_for(bot_id)
    try:
        label = ws.save_label(trace_id, body.verdict, body.note, body.first_failure, by=user.username)
    except KeyError:
        raise HTTPException(404, "No such conversation") from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    await request.app.state.auth.audit(user.username, "analysis.label", bot_id=bot_id, ip=client_ip(request),
                                       detail={"trace": trace_id, "verdict": body.verdict})
    return {"label": label, "summary": ws.summary(), "taxonomy": ws.taxonomy() or None}


@router.put("/admin/analysis/{bot_id}/assignments/{trace_id}")
async def assign_modes(request: Request, bot_id: str, trace_id: str, body: ModesIn,
                       user: User = Depends(admin_user)):
    ws = workspace_for(bot_id)
    try:
        taxonomy = ws.set_assignment(trace_id, body.modes)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    await request.app.state.auth.audit(user.username, "analysis.assign", bot_id=bot_id, ip=client_ip(request),
                                       detail={"trace": trace_id, "modes": body.modes})
    return taxonomy


@router.post("/admin/analysis/{bot_id}/taxonomy/approve")
async def approve_taxonomy(request: Request, bot_id: str, user: User = Depends(admin_user)):
    ws = workspace_for(bot_id)
    try:
        taxonomy = ws.approve_taxonomy(by=user.username)
    except ValueError as e:
        raise HTTPException(409, str(e)) from None
    await request.app.state.auth.audit(user.username, "analysis.approve", bot_id=bot_id, ip=client_ip(request),
                                       detail={"modes": [m["id"] for m in taxonomy["modes"]]})
    return taxonomy
