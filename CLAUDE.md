# agentic-rag-langgraph

A bot-builder engine (`engine/`) and Camillo, the tutoring product built on it (`camillo/`). The course record and product plan live in [ai-system-design-lab](https://github.com/MishallAshraf/ai-system-design-lab). Recruiters read this repo, so keep it clean, honest and well documented.

## Layout

The code is arranged by role (ADR 0049, `docs/architecture.md`):
- **Library:** `engine/` (agent, search, ingest, storage, api, users, builder, quality, tutoring) and `camillo/`. `camillo` imports `engine`, never the reverse.
- **Measuring:** `evals/` and `bench/` for the engine; `camillo/evals/` and `camillo/bench/` for the tutor.
- **Run by hand:** `scripts/`.
- **Lab bench:** `dev/`, which nothing imports.

Rules:
- Files are named by role, never `stepN_`.
- New code goes in the folder for its job.
- Tests mirror the code in `tests/`.
- `tests/test_boundaries.py` enforces these.

Entry points:
- `python -m engine.api.app` (API on :8000)
- `python -m engine.builder.worker` (build worker)
- `python -m engine.users.manage_users` (accounts)
- `python -m engine.agent.guarded` (terminal chat)

Old step names map to new ones in `docs/history.md`.

## Checking work

- **Lint:** `ruff check .` (rules in `pyproject.toml`). A hook runs it after every edit.
- **Tests:** `python -m unittest discover -s tests -t . -v`.
  - Needs Postgres and Redis: `docker compose up -d --wait db redis`.
  - Set `OPENROUTER_API_KEY=placeholder-not-a-key LLM_BASE_URL=http://127.0.0.1:9/v1` so no test can call a real model.
  - The suites that need no database run in a Stop hook before a turn ends. CI runs everything with coverage on every push.
- **Frontend:** `npx tsc -b`, `npm run lint` and `npm run check:math` in `frontend/`.
- **Where things run:** a weak laptop runs only the no-database suites. The full suite and benchmarks run in the GitHub Codespace (skill `/codespace-bench`, subagent `bench-runner`).

## Honesty rules

- **Every number comes from output.** A count, time, score or percentage in an ADR, README, commit message or reply must come from a command run in that session, with the command or results file named. If it wasn't measured, say "not measured" or label it illustrative. Never round a result towards the hoped-for answer.
- **Done means checked.** Don't say something works, passes or is fixed until a command has shown it. If a check was skipped or failed, say so plainly, with the output.
- **Small samples are hints.** With 30 questions, a difference of 1–3 is a hint, not proof. Say so.
- **Cover the cases.** For each change, test the case with no config (unchanged behaviour), the new case, and the edge that could break it (empty input, missing field, another language).

## Conventions

- Every dependency pinned (ADR 0004): runtime in `requirements.txt`, checking tools in `requirements-dev.txt`. `pyproject.toml` reads both.
- A significant decision gets an ADR in `docs/adr/` (skill `/adr`), with the measured numbers and the alternatives.
- Never commit `.env`, downloaded textbooks or builder uploads. A deny rule keeps Claude from reading `.env`.
- No Claude co-author or attribution lines in commits or pull requests. A PreToolUse hook blocks them.
- Folder-specific rules load only when working there: `.claude/rules/` (engine, api, bench, frontend, tests).
