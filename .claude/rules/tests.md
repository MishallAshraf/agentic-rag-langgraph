---
paths:
  - "tests/**"
---

# Writing tests

- A test goes in the folder that mirrors the code it tests: `tests/engine/<area>/`, `tests/camillo/`.
- Tests never call a real model: run them with `OPENROUTER_API_KEY=placeholder-not-a-key LLM_BASE_URL=http://127.0.0.1:9/v1`, and use stand-in graphs or scripted models.
- `tests/__init__.py` points the engine at a throwaway schema and Redis prefix before any suite loads; never set `DATABASE_URL` in a suite. A suite that imports `tests._env` (which creates that schema) needs Postgres and Redis; one that doesn't runs in the Stop hook on any machine.
- For each change, test the case with no config (unchanged behaviour), the new case, and the edge that could break it.
