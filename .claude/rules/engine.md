---
paths:
  - "engine/**"
---

# Working in engine/

- The engine is a general bot builder. It never imports `camillo`, `dev`, `bench`, `evals`, `tests` or `scripts` (`tests/test_boundaries.py` fails if it does).
- Put new code in the folder for its job (docs/architecture.md, "Where a new thing goes"). Don't add modules at `engine/`'s top level, and never name a file after a build step.
- A tutoring-specific feature goes in `engine/tutoring/` and is switched on by a field in the bot's YAML, so a bot that doesn't set it never reaches the code (ADR 0049).
- Find the repository root with `from engine import ROOT`, not `Path(__file__).parent.parent`.
- Permissions are enforced in code, never by the model's prompt.
