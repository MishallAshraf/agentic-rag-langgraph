"""The bot-builder engine: agents, retrieval, guardrails, the API and the bot builder.

Run its commands from the repository root as modules, for example `python -m engine.api.app`.
The engine never imports `camillo` (tests/test_boundaries.py checks it).
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # the repository root: bots/, documents/, data/ live here
