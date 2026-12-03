"""The audit log for admins: latest events and the hash-chain check (engine/users/auth.py)."""


from fastapi import APIRouter, Depends, Request

from engine.api.deps import admin_user
from engine.users.auth import User

router = APIRouter()


@router.get("/admin/audit")
async def audit_log(request: Request, limit: int = 50, user: User = Depends(admin_user)):
    auth = request.app.state.auth
    intact, rows, broken_at = await auth.verify_audit()
    return {"chain": {"intact": intact, "rows": rows, "broken_at": broken_at},
            "entries": await auth.audit_entries(min(max(limit, 1), 500))}
