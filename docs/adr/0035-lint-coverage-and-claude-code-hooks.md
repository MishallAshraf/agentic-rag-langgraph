# 0035. Lint and coverage in CI, Claude Code hooks, and honesty rules

- Status: Accepted
- Date: 2026-11-29
- Step: Camillo Phase 2, between Steps 12 and 13

## Context

Much of this code is written with Claude Code. Two things went wrong in earlier steps. Each was caught by hand:

- **Claims nothing had measured:** an ADR draft gave an embedding time and a reason a model failed, but neither came from output (Step 12).
- **Python slips CI didn't look for:** CI ran only the tests. Nothing checked for unused imports, undefined names or likely bugs, and nothing showed which code the tests never run.

Third-party skill and agent packs were considered (Superpowers, Everything Claude Code). Their reviewers duplicate the built-in `/code-review` and `/security-review`, and their extra parts are instructions Claude may or may not follow. What enforces a rule is code that runs and fails loudly.

## Decision

- **ruff in CI and after every edit.** `ruff.toml` lists the rules explicitly: syntax, pyflakes, bugbear and import order. A new ruff version can't change what is checked. FastAPI's `Depends()` defaults (B008) are allowed.
- **Coverage in CI.** `coverage run` wraps the test suite. `.coveragerc` counts `engine/` and `camillo/`, but not the hand-run benchmarks. The build fails below 60%.
- **Two Claude Code hooks, committed in `.claude/settings.json`:**
  - after each Edit or Write of a `.py` file, ruff checks it. Problems go back to Claude (exit code 2) to fix in the same turn;
  - before Claude ends a turn that changed Python files, the suites that need no database run. Failures keep it working. `stop_hook_active` lets it stop on the second try, so a test it can't fix never traps it in a loop.
- **Honesty rules in `CLAUDE.md`:**
  - every number comes from output in that session;
  - "done" means a command showed it;
  - small samples are hints;
  - each change tests the no-config case, the new case and an edge case.
- Checking tools pinned in `requirements-dev.txt` and installed in CI and the Codespace.

## Measured

| | Before | After |
| --- | --- | --- |
| ruff findings (rules in `ruff.toml`) | 41 | 0 |
| Line coverage, 128 tests (Codespace) | not measured | 62% (4,431 lines, 1,679 not run) |
| Stop hook: suites without a database | – | 60 tests, 16 s on the laptop; a failing test blocks the stop (exit 2) |

**The 41 findings:**
- 23 were import order, fixed automatically;
- 8 `zip()` calls got an explicit `strict=`: `True` where both lists must be the same length, `False` for the builder's passages and the model's drafts, where stopping at the shorter list is intended;
- 3 closures used a loop variable. Each is called inside the same iteration, so none was a live bug. The variable is now bound explicitly;
- the rest were unused loop variables, one-letter names and an f-string with no placeholders.

**Least-covered code worth tests:**
- `engine/search_graph.py`, 46%: the grader loop runs only with a model;
- `engine/retrieval.py`, 47%;
- `engine/step10_builder.py`, 35%.

The 0% files are command-line scripts and migrations run by hand.

## Alternatives considered

- **A skill or agent pack** (Superpowers, Everything Claude Code): advice rather than checks, and it overlaps the built-in reviewers and this repo's own step process.
- **Running the full suite in the Stop hook:** needs Postgres and Redis, which the laptop doesn't run. CI covers it on every push.
- **ruff's default rule set:** it changes between versions. With 0.17.6 it reported 158 findings, mostly style.

## Consequences

- A turn that breaks a no-database test can't quietly end as "done". DB-backed failures still surface only in CI or the Codespace.
- Raise `fail_under` as tests are added. Lowering it needs a reason in the commit.
- The hooks fire only in sessions opened in this repository.
