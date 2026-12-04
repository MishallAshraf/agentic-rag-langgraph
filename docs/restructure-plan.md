# Restructure plan: arrange the repo by role, not by build order

Status: proposed, not started. Written 2026-12-03 from the repo at `9dfb60e` (`phase-2`).

## Why

The code is arranged in the order it was learned:
- `step4_agent.py` → `step5_agent.py` → `step7_agent.py` → `step9_agent.py`, each importing the one before;
- 44 files flat in `engine/`.

A reader (a recruiter, a new contributor, or Claude) can't answer "where is the fact check?" or "where does memory live?" without reading four files in order. The goal is that every folder has one job and every file is named after what it does.

**Rules for the whole restructure**
- **No behaviour change.** Files move and get renamed. Logic is not rewritten. A PR that moves code never also changes it.
- **`git mv`** for every move, so `git log --follow` keeps each file's history.
- **Small PRs, one kind of move each.** Every PR must pass the same checks as the baseline (below) before the next one starts.
- **Feature work pauses** in this repo while a PR is open, so other sessions don't edit files that are moving.
- **ADRs are history and stay unedited.** Old file names in them are mapped in `docs/history.md`.

## Where things stand (measured 2026-12-03)

| Fact | Value | How it was found |
| --- | --- | --- |
| Files directly in `engine/` | 44 | `ls engine` |
| Largest file | `engine/api.py`, 975 lines | `wc -l engine/*.py` |
| Lines in `engine/` | 8,520 | same |
| README length | 424 lines | `wc -l README.md` |
| Engine modules nothing imports | `api_client`, `migrate_chroma`, `migrate_sqlite_auth`, `migrate_sqlite_checkpoints` (entry points or one-off scripts) | AST import scan |
| `engine/` importing `camillo/` | none | same scan |
| Tutoring code inside the engine | `arithmetic`, `context`, `difficulty`, `hints`, `math_check`, `profile`, `search_first`, imported by `step7_agent`, `step9_agent`, `api`, `auth`, `manage_users`, `tool_registry` | `grep` of engine imports |

The **test count, coverage and ruff findings** are recorded in PR 0, from a run. They're not listed here because they haven't been measured on this commit.

## Target layout

```
RAG/
├── README.md                one screen: what, diagram, run, results
├── CLAUDE.md                commands, rules, and a map of this layout
├── pyproject.toml           package, dependencies, ruff, coverage (replaces ruff.toml, .coveragerc)
├── bots/                    bot files (unchanged)
├── engine/                  the bot builder: never imports camillo
│   ├── agent/               the live agent graph
│   │   ├── graph.py           answer → fact check → revise           (was step7_agent)
│   │   ├── guarded.py         input/output checks around it           (was step9_agent)
│   │   ├── memory.py          summarising, threads                    (was step5_agent)
│   │   ├── approval.py        human approval of tools                 (was step4_agent)
│   │   ├── research.py        planner, researchers, writer            (was step14_research)
│   │   ├── context.py, token_usage.py, guardrails.py
│   │   └── cli.py             the terminal chat (the main() of the step files)
│   ├── tutoring/            features a bot switches on in its yaml (see "Tutoring code")
│   │   └── arithmetic.py, difficulty.py, hints.py, math_check.py, profile.py, search_first.py
│   ├── search/              retrieval.py, search_graph.py (→ graded.py), tools.py, tool_registry.py
│   ├── ingest/              loaders.py (was step1_ingest), clean.py (was step6_ingest), ingest.py, lineage.py
│   ├── storage/             db.py, vectorstore.py, shared.py (Redis), store/*.sql
│   ├── api/                 app.py + one router per area:
│   │                          auth.py, chat.py, builds.py, analysis.py, audit.py; idempotency.py, webhooks.py
│   ├── users/               auth.py (AuthStore), manage_users.py
│   ├── builder/             draft.py (was step10_builder), service.py (was builds.py), worker.py
│   ├── quality/             analysis.py, improve.py, evals/ (was top-level evals/)
│   ├── bench/               the Phase 1 benchmarks (was top-level loadtest/)
│   ├── bot_config.py, llm.py
│   └── mcp_servers/         (was top-level mcp_servers/)
├── camillo/                  the tutoring product (unchanged inside: bench/, evals/, textbooks/, textbook.py, ingest_textbook.py)
├── frontend/                (unchanged)
├── tests/
│   ├── engine/              mirrors engine/ (tests/engine/agent/, tests/engine/search/ …)
│   ├── camillo/
│   └── test_boundaries.py   engine never imports camillo; nothing imports a deleted path
├── scripts/                 api_client.py, run_api.sh, start_copies.sh
├── deploy/                  docker-compose.yml, nginx, pg_hba, replica, devcontainer notes
└── docs/
    ├── adr/                 unchanged
    ├── architecture.md      the layer diagram and what calls what
    ├── history.md           the Step 1–17 and Phase 1–2 diary (from the README) + old → new file names
    └── roadmap.md
```

`docker-compose.yml` and `.devcontainer/` stay where the tools expect them. Only their contents change.

## Tutoring code: a decision to record (ADR 0039)

The tutoring modules are switched on per bot by yaml fields that already exist: `search_first`, `thinking`, `hints_not_answers`, `verify_answers`. So the engine's design is already "features turned on by config". Moving them into `camillo/` would make the engine import `camillo`, or would need a plug-in registry that nothing else uses yet.

**Recommendation:** gather them into `engine/tutoring/` now. Their docstrings would say they're switched on per bot, and a test would make sure they're only reached through those yaml fields. A plug-in registry would move them to `camillo/` later, once a second product needs the engine without them. Record this in ADR 0039, with the revisit trigger.

`profile.py`'s `student_profiles` table lives in `engine/store/schema.sql`. It stays there and moves with the module.

## The PRs, in order

Each PR branches from the previous one's merge. "Checks" means:
- ruff reports 0 findings;
- the full test suite passes with the PR 0 count (no test lost);
- coverage is at least the PR 0 figure;
- the checkpoint check passes;
- the smoke benchmarks give the same numbers as PR 0.

### PR 0: prepare

- Merge `phase-1` (PR #1) into `main`, then `phase-2`, so the restructure starts from one branch.
- Commit or drop the stray Docling files (`camillo/bench/bench_docling.py`, `results/docling.json`).
- Tag `pre-restructure`.
- **Baseline, from runs in the Codespace, saved to `docs/restructure-baseline.md`:**
  - number of tests passing;
  - coverage %;
  - ruff findings;
  - `python -m camillo.bench.bench_retrieval` (24 of 30 at Step 11);
  - one live tutor turn through the API;
  - loading an existing saved conversation.
- **Checkpoint check:** LangGraph saves conversation state in Postgres. If any saved object carries its class's module path (for example `engine.step7_agent.…`), renaming the module would break old conversations. Before PR 2, list the module paths stored in the `checkpoints` tables. If any are found, add an alias for them or migrate them.
- Delete leftovers on disk, only after you confirm: untracked `chroma_db/`, `chunks/`, `chunks_clean/`, root `__pycache__/`.

**Done when:** one branch, a tag, and a baseline file whose numbers all come from commands named in it.

### PR 1: guard rails before moving anything

- `tests/test_boundaries.py`: fails if any `engine/` file imports `camillo`, or if anything imports `archive`.
- `pyproject.toml` replaces `ruff.toml`, `.coveragerc` and `requirements-dev.txt`. CI and the devcontainer read it. Keep `requirements.txt` pinned (ADR 0004).

**Done when:** checks green. The boundary test fails on a planted bad import, and passes without it.

### PR 2: the agent, named by role

- `git mv` the step files to `engine/agent/` as in the layout.
- Split each step file's `main()`, `drive()` and `print_*` into `agent/cli.py`.
- Delete the old graphs nothing serves: `step4_agent.build_graph` and `step5_agent.build_graph`, if the import scan confirms no caller (git keeps them).
- Update every import, and the `python -m` commands in the README, hooks, CI and benchmarks.

**Done when:** checks green; `python -m engine.agent.cli` chats; no `step` in any engine file name.

### PR 3: the rest of the engine into folders

- Move to `search/`, `ingest/`, `storage/`, `users/`, `builder/`, `quality/` and `tutoring/`.
- Move `evals/` to `engine/quality/evals/`, `loadtest/` to `engine/bench/`, `mcp_servers/` to `engine/mcp_servers/`.
- Fix the `Path(__file__).parent.parent` lookups: `api.py`, `bot_config.py`, `tool_registry.py`, `vectorstore.py`, `manage_users.py`, `migrate_sqlite_auth.py` and `step14_research.py` find `bots/` and `store/` this way. One `ROOT` constant in `engine/__init__.py` replaces all of them.
- Write ADR 0039 (tutoring code).

**Done when:** checks green; `engine/` has at most 4 files at its top level.

### PR 4: split `api.py`

- One FastAPI `APIRouter` per area. The groups come from today's routes:
  - **auth:** `/auth/login`, `/logout`, `/me`
  - **chat:** `/bots`, threads, messages, approval
  - **builds:** `/admin/builds/*`
  - **analysis:** `/admin/analysis/*`
  - **audit:** `/admin/audit`
- `app.py` keeps startup, middleware, `/health` and the router includes.

**Done when:** checks green; every route answers as before, checked by listing `app.routes` before and after (same paths and methods); no file in `api/` is over 300 lines.

### PR 5: one home for tests

- `tests/` becomes `tests/engine/<area>/` and `tests/camillo/`, each folder with `__init__.py` so `unittest discover` finds them.
- Update the Stop hook's suite discovery to `rglob`.

**Done when:** the PR 0 test count, the same tests by name, and the hook still runs the no-database suites.

### PR 6: remove the past, rewrite the front page

- Delete `archive/` (it's in the tag).
- Delete `migrate_chroma.py` and `migrate_sqlite_*.py`: one-off migrations already run (ADRs 0026 and 0027 describe them, and git keeps the code).
- The README becomes one screen:
  - what Camillo and the engine are;
  - the layer diagram;
  - how to run it;
  - the results table;
  - links.
- The step diary moves to `docs/history.md`, with an old → new file-name table.
- Add `docs/architecture.md`.
- Reconcile `docs/ROADMAP.md` with the course repo's `docs/camillo-product.md`: one is the source and the other links to it.

**Done when:** README under 120 lines; every old file name in an ADR appears in the history table.

### PR 7: Claude Code setup

- `CLAUDE.md`: add the layout map and the rule "engine never imports camillo". Keep it under 200 lines.
- `.claude/rules/`, each with `paths:`:
  - `frontend.md` (`frontend/**`);
  - `bench.md` (`camillo/bench/**`, `engine/bench/**`: every number from a results file, the model checked against the fallback);
  - `engine.md` (`engine/**`: no tutoring words outside `engine/tutoring/`).
- `.claude/skills/`:
  - `codespace-bench` (copy, run with the key decoded inline, fetch results; `disable-model-invocation: true`);
  - `adr` (write the next ADR from the template and add its README row).
- `.claude/agents/bench-runner.md`: Bash and Read only, a cheaper model, for long Codespace runs.
- **Hooks:**
  - a `PreToolUse` hook that blocks `git commit` messages with a `Co-Authored-By: Claude` line;
  - a deny rule on reading `.env`.

**Done when:**
- `/context` shows the rules load only for matching files;
- the skill runs a benchmark end to end;
- a test commit with the co-author line is blocked.

## Numbers to report at the end (from runs, not from this plan)

| | Before | After |
| --- | --- | --- |
| Files at `engine/` top level | 44 | ≤ 4 |
| Largest file | 975 lines | ≤ 300 (target) |
| README | 424 lines | ≤ 120 |
| Tests passing | PR 0 baseline | same |
| Coverage | PR 0 baseline | ≥ same |
| Step 11 pages found (bench_retrieval) | PR 0 baseline | same |

## Risks

- **Old conversations stop loading** if a moved class's module path is stored in the checkpoints. PR 0's checkpoint check catches it before anything moves.
- **The Codespace and saved commands use old paths:** `python -m engine.step9_agent`, `engine.manage_users` and others. Each PR greps for `-m engine.` in docs, hooks, CI, `.devcontainer` and the benchmarks, and updates them in the same PR.
- **Other sessions editing moving files.** Pause feature work while a restructure PR is open.
- **Time:** about seven 60–90 minute sittings, PR 2 and PR 3 being the longest (estimate, not measured).
