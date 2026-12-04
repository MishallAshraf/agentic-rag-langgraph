# The restructure: what changed, why, and how it was checked

Between Camillo Phase 2 and Phase 3 (December 2026), the repository was rearranged. Before, it followed the order the code was learned in. Now it follows what each piece does. No feature was meant to change. This log has one section per commit on the `restructure` branch: what changed, why, what it improved, and the check that showed nothing broke.

The decision itself is [ADR 0049](adr/0049-layout-by-role.md). The plan made before starting is [restructure-plan.md](restructure-plan.md). The old → new name for every moved file is in [history.md](history.md).

## How "nothing broke" was checked

Before the first move, the last commit (`9dfb60e`) was tagged `pre-restructure` and measured. After every stage, the same checks ran in the GitHub Codespace (Postgres and Redis running, no real model), and every difference had to be explained:

| Check | What it compares |
| --- | --- |
| `ruff check .` | Lint findings: 0 before |
| Full test suite with coverage | Number run, failures, and every test name, before vs after |
| API routes | Method, path and handler name of every route in the app, dumped from the app object, diffed against the baseline |
| Benchmarks that need no model | `bench_math_check`, `bench_arithmetic` and `bench_retrieval` output, diffed against the baseline with timings removed |
| Saved conversations | Do LangGraph checkpoints store Python module paths? If they did, moving modules would break old conversations |
| CI | The GitHub Actions `tests` workflow on every pushed commit |

The baseline at `pre-restructure`:
- ruff clean;
- 220 tests, OK, coverage 69%;
- 21 routes under `/v1` and the same 21 without the prefix;
- 106 checkpoints and 263 writes scanned, with no `engine.` or `camillo.` module path stored. Moving modules therefore cannot break a saved conversation.

## Stage 1: engine folders by role (`69c8bb5`)

**What.** The 42 Python files flat in `engine/` moved into nine folders, one per job: `agent/`, `search/`, `ingest/`, `storage/`, `api/`, `users/`, `builder/`, `quality/` and `tutoring/`. Files were renamed by what they do, for example:
- `step7_agent.py` → `agent/fact_checked.py`
- `step9_agent.py` → `agent/guarded.py`
- `step10_builder.py` → `builder/draft.py`

Other moves:
- one-off migrations and the API client → `scripts/`;
- `loadtest/` → `bench/`;
- the archived learning steps → `dev/early_steps/` (still runnable).

`engine/__init__.py` now defines `ROOT`, so no module works out the repository root by counting parent folders.

**Why.** To find the fact check, a reader had to know it was "step 7" and that step 9 imports step 7, which imports step 5, which imports step 4. A name like `step7_agent` says when the code was written, not what it does. Recruiters, a new contributor and Claude all navigate by name.

**How it improved the system.**
- The engine's top level went from 42 Python files to 3 (`__init__.py`, `bot_config.py`, `llm.py`).
- Each folder answers one question ("where is retrieval?" → `search/`).
- Every move was `git mv`, so `git log --follow` keeps each file's history.

**Checked.**
- 220 tests OK, the same 217 test names (the 3-name gap is explained under Stage 4).
- Routes: 0 differences.
- Smoke benchmarks: 0 differing lines.
- Coverage 69% → 72%. This is not new testing. The migration scripts moved out of the measured code, so the denominator shrank (5126 → 4969 statements).

## Stage 2: `pyproject.toml` and a boundary test (`1e9c465`)

**What.**
- One `pyproject.toml` replaces `ruff.toml` and `.coveragerc`. It declares the package, reads the pinned dependencies from `requirements*.txt` (pins stay in one place, ADR 0004), and holds the ruff and coverage settings, with coverage required to stay at or above 60%.
- `tests/test_boundaries.py` turns the layout rules into tests:
  - `engine` may not import `camillo`;
  - nothing shipped may import `dev`, `bench`, `evals`, `tests` or `scripts`;
  - no file may be named `step…`;
  - nothing new may be added at the engine's top level.

**Why.** A rule in a README is forgotten. A rule in a test fails the build. Karpathy's repositories keep the library apart from what you run and what you measure; this test is how that stays true.

**How it improved the system.**
- `pip install -e .[dev]` installs the project (checked in the Codespace: `import engine, camillo` works afterwards).
- One config file instead of three.
- The layout can't quietly decay. The test that plants a bad import shows the check really catches one.

**Checked.** 224 tests OK: the 220 plus the 4 boundary tests.

## Stage 3: `api.py` split by area (`742daa8`)

**What.** The 975-line `engine/api.py` became a package. The largest file is 216 lines:
- `app.py`: app, startup, middleware, `/health`;
- `platform.py`: which bots are served;
- `deps.py`: sign-in, limits, locks, idempotency;
- `streaming.py`: turning a graph run into server-sent events;
- `routes/`: `auth`, `chat`, `audit`, `builds`, `analysis`.

Code moved by line range, not retyped.

**Why.** One 975-line file held five unrelated areas. A change to sign-in meant scrolling past streaming and builds, and a merge conflict anywhere touched everything.

**How it improved the system.** Each area can be read, tested and changed on its own, and the dependencies (`deps.py`) are visible in one place. One intended change: `.env` now loads in `engine/api/__init__.py`, because the new modules read their settings when imported. Before the split, `api.py` loaded it at the top, so the behaviour is the same.

**Checked.**
- 224 tests OK.
- Routes: 0 differences, so every path, method and handler name is the same, with and without `/v1`.
- Four tests that reached into `api.` now import from the module that owns the name.

## Stage 4: tests mirror the code (`a6d0a86`)

**What.** The 27 test files moved from one flat `tests/` folder to `tests/engine/<area>/` and `tests/camillo/`. The Stop hook now finds suites by searching folders, not by a fixed list.

**Why.** "Where are the tests for `search/graded.py`?" now has one answer: `tests/engine/search/`.

**Checked.**
- 224 tests OK, coverage 72%, routes 0 differences.
- The comparison script reported 3 "missing" names. Those came from parsing the log, where a log line printed by the code under test landed on the same line as a test result.
- A direct comparison of the test IDs the loader collects (class and method, before vs after) shows **none of the 220 lost**.

**Missed here, found in Stage 7.** These checks passed, but this stage introduced a bug. See Stage 7.

## Stage 5: documentation (`831fdca`)

**What.**
- The 424-line README was a build diary. It moved to [history.md](history.md), with a table mapping old names to new ones.
- The new [README](../README.md) is 87 lines: what Camillo is, a diagram, how to run it, the measured results, and where things are.
- [architecture.md](architecture.md) describes the layers and how a turn flows.
- [ADR 0049](adr/0049-layout-by-role.md) records the decision and the alternatives.
- The roadmap points to the single product plan.
- `.env.example` commands use the new module paths.

**Why.** A reader gets about a minute. The diary was valuable history but the wrong front page.

**How it improved the system.** Someone can now go from the README to a running tutor without reading the history. Every result in the README is a number that was measured earlier (`camillo/README.md` and the ADRs name the results files).

**Checked** in the Codespace:
- `pip install -e .[dev]`, then `import engine, camillo`;
- every module the README runs resolves at its new path;
- `manage_users --help` lists its commands;
- `python -m engine.api.app` starts in about 6 s, with `/health` reporting 5 bots, the bot list asking for sign-in (401, as before) and `/docs` loading.

The textbook download and ingestion were not rerun; their code did not change.

## Stage 6: Claude Code setup (`b7fe55b`)

**What.**
- `CLAUDE.md`: 23 → 50 lines, describing the new layout and entry points, how to check work, and the honesty rules.
- Path-scoped rules in `.claude/rules/` (engine, api, bench, frontend, tests). Each loads only when Claude works in those files.
- Two skills: `/codespace-bench` for running benchmarks in the Codespace and `/adr` for writing a decision record.
- A `bench-runner` subagent.
- A deny rule so Claude cannot read `.env`.
- A PreToolUse hook (`no_ai_attribution.py`) that blocks a commit, tag or pull request crediting Claude, with 4 tests in `tests/test_claude_hooks.py`.

**Why.**
- A rule only Claude's memory holds gets broken. A hook enforces it.
- Path-scoped rules keep `CLAUDE.md` short: each folder's rules load only where they apply.
- `.env` holds API keys, which Claude has no reason to read.

**Checked.** 228 tests OK in the Codespace: the 224 plus the 4 hook tests. The hook blocks the three attribution forms, including a message passed in a file, and lets clean commits and `git log --grep` through.

## Stage 7: test isolation fixed (`c6eff0b`)

**The bug.** The full suite failed with 6 errors on its second run after Stage 4 ("user 'alice' already exists"). The first run after Stage 4 had passed, and so had CI.

The cause:
- `engine/storage/db.py` reads `DATABASE_URL` once, when it is first imported.
- `tests/_env.py` points that setting at a throwaway schema, but only for suites that import it.
- In the flat layout, `test_analysis.py` sorted first and imported `_env.py` before anything else, so the throwaway schema was always in place. That was luck, not design.
- After Stage 4, `tests/engine/agent/test_context.py` sorted first. It imports the engine without `_env.py`, so the engine read the real database address. The suites after it wrote their test users into the Codespace's real database.

CI didn't catch it because CI starts with an empty database every time, so "already exists" can't happen there.

**What.**
- The test settings (database schema, Redis prefix, quota) moved into `tests/__init__.py`. Python imports it before any suite, whatever the order.
- `_env.py` still creates the schema and drops it after the run.
- `_env.py` now raises an error if the engine loaded its settings first.
- `tests/test_isolation.py` checks that the engine's database address and Redis prefix belong to the test run.

**How it improved the system.** Test isolation no longer depends on file names sorting in a lucky order. If it ever breaks again, a test says so on the first run instead of the second.

**Checked.**
- Full suite in the Codespace: 230 run, OK, then OK again on a second and third run.
- 0 throwaway schemas left behind.
- Routes 0 differences, smoke benchmarks 0 differing lines, coverage 72%, ruff clean.
- CI green on `c6eff0b`.

**Cleaned up afterwards (with approval).** The run that exposed the bug had left these in the Codespace's development database, all from 05:58 on 2026-12-03:
- 12 test users and their rows: 12 sessions, 10 threads, 5 grants, 4 usage rows, 4 idempotency keys and 1 profile, with no saved checkpoints;
- 56 audit rows (ids 25–80) at the end of the hash chain. One test deliberately alters audit rows to check that tampering is detected, so the chain reported "BROKEN at row 56".

All of these were deleted in transactions. Afterwards, `manage_users audit --verify` reports "Audit log intact: 24 rows". The real accounts (`ltadmin`, `demo_student`) and the demo student's grant and profile are unchanged. The Redis keys the run wrote expire on their own.

## Before and after

| Measure | `pre-restructure` | After | Command or source |
| --- | --- | --- | --- |
| Python files at the engine's top level | 42 | 3 | `git ls-tree` / `ls engine/*.py` |
| Files named `step…` in `engine/` | 8 | 0, enforced by a test | `git ls-tree -r` |
| Largest API file | 975 lines (`api.py`) | 216 lines (`api/streaming.py`) | `wc -l` |
| README | 424 lines | 87 lines | `wc -l` |
| Tests | 220, OK | 230, OK, repeatable; none of the 220 lost | Codespace full suite; loader ID comparison |
| Coverage | 69% | 72% (smaller denominator: scripts moved out, not new tests) | `coverage report` |
| API routes | 42 (21 + 21) | the same 42 | route dump diff: 0 lines |
| Benchmarks needing no model | baseline | identical | output diff: 0 lines |
| Checkpoints storing module paths | none | none | checkpoint scan |
| CI | green | green on every pushed head (5 runs) | GitHub Actions `tests` |
| Lint and coverage config files | 2 (`ruff.toml`, `.coveragerc`) | 1 (`pyproject.toml`) | |

## Changes from the plan

- **`evals/` stayed at the top level** instead of moving under `engine/`. It is measurement, not library code, and the boundary test now keeps the library from importing it.
- **`loadtest/` became `bench/` at the top level**, next to `evals/`, for the same reason. `start_copies.sh` went to `scripts/`.
- **The archive was kept, not deleted.** It moved to `dev/early_steps/` and still runs, because "no feature destroyed" includes the learning steps.
- **The migrations were kept** in `scripts/migrations/`, because an old database may still need one.
- **`quality/analysis.py` (723 lines) and `quality/improve.py` (638 lines) were not split.** Each is one pipeline that reads top to bottom. The reason is in ADR 0049.
- **The tutoring features stay in `engine/tutoring/`**, not `camillo/`. Each is switched on per bot, and moving them would need a plug-in registry with only one user. The trigger for revisiting is in ADR 0049.
- **Stage 7 was not planned.** It fixes a bug that Stage 4 introduced and the per-stage checks missed.

## What this does not cover

- No model was called. Answer quality wasn't re-measured, because no prompt, retrieval setting or graph changed.
- The frontend wasn't changed and wasn't re-checked beyond CI.
- The laptop's virtual environment is missing `sympy`. Its quick suites fail there on that import, before and after the restructure alike, so the full suite was run in the Codespace.
