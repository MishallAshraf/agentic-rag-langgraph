"""The HTTP API: the FastAPI app (app.py), one router per area (routes/), who may do what (deps.py),
streaming a turn (streaming.py), the served bots (platform.py), idempotency keys and webhooks.

.env is loaded here, before any module of the package reads its API_* settings.
"""

from dotenv import load_dotenv

load_dotenv()
