---
paths:
  - "engine/api/**"
  - "frontend/src/api.ts"
---

# Working on the API

- One router per area in `engine/api/routes/`. Shared checks (sign-in, access, limits, locks, idempotency keys) live in `engine/api/deps.py`; never repeat them in a route.
- A new route is served under `/v1` automatically (app.py includes every router twice: with the prefix and, deprecated, without it).
- Not found and not allowed both answer 404, so nobody can probe which bots or conversations exist.
- Anything a student sees passes through `streaming.for_students`, which is deny by default: a new event type is hidden from students until it is listed there.
- Settings are read with `os.getenv` at import; `engine/api/__init__.py` loads `.env` first.
