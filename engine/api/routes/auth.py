"""Sign-in: POST /auth/login (session cookie), POST /auth/logout, GET /auth/me."""

import os

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from engine.api.deps import COOKIE_NAME, client_ip, current_user
from engine.users.auth import SESSION_TTL_S, User

COOKIE_SECURE = os.getenv("API_COOKIE_SECURE", "false").lower() == "true"  # true behind HTTPS

router = APIRouter()


class LoginIn(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=200)


@router.post("/auth/login")
async def login(request: Request, response: Response, body: LoginIn):
    auth, ip = request.app.state.auth, client_ip(request)
    limiter, key = request.app.state.login_limiter, f"{ip}|{body.username}"
    wait = await limiter.retry_after(key)  # only failures count, so signing in often is fine
    if wait:  # slows down password guessing
        await auth.audit(body.username[:64], "auth.login_blocked", ip=ip)
        raise HTTPException(429, "Too many sign-in attempts. Try again in a minute.",
                            headers={"Retry-After": str(wait)})
    user = await auth.authenticate(body.username, body.password)
    if user is None:
        await limiter.failed(key)
        await auth.audit(body.username[:64], "auth.login_failed", ip=ip)
        raise HTTPException(401, "Wrong username or password.")  # never says which one
    token = await auth.start_session(user.username)
    response.set_cookie(COOKIE_NAME, token, max_age=SESSION_TTL_S, httponly=True, samesite="strict",
                        secure=COOKIE_SECURE, path="/")
    await auth.audit(user.username, "auth.login", ip=ip)
    return {"username": user.username, "role": user.role, "usage": await auth.usage_today(user.username)}


@router.post("/auth/logout", status_code=204)
async def logout(request: Request, response: Response, user: User = Depends(current_user)):
    await request.app.state.auth.end_session(request.cookies[COOKIE_NAME])
    response.delete_cookie(COOKIE_NAME, path="/")
    await request.app.state.auth.audit(user.username, "auth.logout", ip=client_ip(request))


@router.get("/auth/me")
async def me(request: Request, user: User = Depends(current_user)):
    return {"username": user.username, "role": user.role,
            "usage": await request.app.state.auth.usage_today(user.username)}
