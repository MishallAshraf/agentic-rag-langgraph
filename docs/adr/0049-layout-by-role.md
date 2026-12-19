# 0049. Arrange the code by role, and keep the tutoring features in the engine for now

- Status: Accepted (done, checked against a baseline)
- Date: 2026-12-03
- Step: the restructure between Camillo Phase 2 and Phase 3 ([restructure.md](../restructure.md))

## Context

The code was arranged in the order it was learned:
- `step4_agent.py` → `step5_agent.py` → `step7_agent.py` → `step9_agent.py`, each importing the one before;
- 42 Python files flat in `engine/`;
- a 975-line `api.py`;
- a 424-line README that was a build diary.

To find the fact check or the memory, a reader (a recruiter, a new contributor, or Claude) had to read four files in order. Phase 3 adds evals, tracing, privacy and school workspaces, so the cost of moving files only grows from here.

## Decision

**Folders by role.** `engine/` gets one folder per job: `agent/`, `search/`, `ingest/`, `storage/`, `api/`, `users/`, `builder/`, `quality/` and `tutoring/`. Files are named for what they do: `step7_agent.py` became `agent/fact_checked.py`. The full map is in [history.md](../history.md).
- `api.py` is split into one router per area, plus `deps.py`, `streaming.py` and `platform.py`.
- Tests mirror the code.
- The build diary becomes `docs/history.md`, and the README fits on one screen.

**Layout from Karpathy's repos** (nanochat, nanoGPT):
- the library (`engine/`, `camillo/`) is kept apart from things you run (`scripts/`), things that measure (`bench/`, `evals/`) and the lab bench (`dev/`);
- the old learning steps move to `dev/early_steps/` and still run. Nothing shipped imports them.

**Rules in code, not prose.** `tests/test_boundaries.py` fails if:
- `engine/` imports `camillo/`, or anything shipped imports `dev/`, `bench/`, `evals/`, `tests/` or `scripts/`;
- a file is named `step…`;
- a module is added at `engine/`'s top level.

**The tutoring features stay in the engine, in `engine/tutoring/`.** Arithmetic and math checks, hints, difficulty, search-first and the learner profile are each switched on by a field in a bot's YAML (`search_first`, `thinking`, `hints_not_answers`, the `check_math` tool). A bot that doesn't set the field never reaches the code.
- Moving them into `camillo/` would need one of two things. Either the engine imports `camillo` (breaking the rule above), or a plug-in registry that nothing else needs yet.
- **Revisit** when a second product uses the engine and must not ship these features. Then the registry earns its keep, and `engine/tutoring/` moves to `camillo/tutoring/`.

**No logic change.**
- Every move is `git mv`, so `git log --follow` keeps each file's history.
- Code that changed files was copied by line range, not retyped.
- The one change in behaviour on purpose: `.env` now loads in `engine/api/__init__.py`. The new modules read their settings when imported, so `.env` must load first, as it did before the split.

## Checked

Each step was run in the Codespace against the baseline taken at the tag `pre-restructure` (9dfb60e). Commands are in [restructure.md](../restructure.md).

| Check | Before | After |
| --- | --- | --- |
| ruff | 0 findings | 0 findings |
| Tests | 220 run, OK | 230 run, OK, twice in a row; none of the 220 lost (10 new: layout, hooks, test isolation) |
| API routes (method, path, handler name) | 21 under `/v1` and 21 without | the same 42, no difference |
| Benchmarks needing no model (`bench_math_check`, `bench_arithmetic`, `bench_retrieval`) | baseline output | identical output (timings ignored) |
| Saved conversations that store a module path | none (106 checkpoints, 263 writes scanned) | none, so old conversations still load |

## Alternatives

- **Leave the files where they were and only rewrite the README.** Cheaper, but the file names would still mislead every reader, and Claude would keep copying the step-by-step pattern.
- **Move the tutoring code into `camillo/` with a plug-in registry now.** Correct in the long run, but a registry with one user is speculation. Its revisit trigger is recorded above.
- **Split the large quality files too** (`quality/analysis.py`, 723 lines; `quality/improve.py`, 638 lines). Each is one pipeline that reads top to bottom. Splitting them would be churn without a reader's question it answers. Revisit if either grows a second job.

## Consequences

- **Old commands change:** `python -m engine.step9_agent` becomes `python -m engine.agent.guarded`, and `python -m engine.api` becomes `python -m engine.api.app`. The old → new table is in [history.md](../history.md).
- **ADRs 0001–0048 keep the old file names.** They are records of their time.
- **Branches with work under the old paths** need a rebase with the same renames.
