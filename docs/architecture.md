# Architecture

How the code is arranged, what calls what, and the rules that keep it that way. Why each part exists: the ADRs. How it was built, step by step: [history.md](history.md).

## Layers

Arrows point one way. Each layer may use the ones below it, never the ones above. `tests/test_boundaries.py` checks the rules marked ✓ on every run.

```
 camillo/               the product: textbook loader, benchmarks, eval sets        imports engine ✓ (never the reverse)
 ─────────────────────────────────────────────────────────────────────────────
 engine/api/           HTTP: one router per area; sign-in, limits, locks; streaming a turn
 engine/builder/       documents + a use case → a reviewed bot (a queued job, a worker)
 engine/quality/       error analysis, the improvement loop
 ─────────────────────────────────────────────────────────────────────────────
 engine/agent/         the graphs: answer, fact check, guardrails, memory, approval, research team
 engine/tutoring/      features a bot turns on in its yaml: search first, thinking, check_math, hints, profile
 engine/search/        graded search, retrievers, the tool registry
 engine/ingest/        loaders, chunking, lineage
 ─────────────────────────────────────────────────────────────────────────────
 engine/storage/       Postgres (users, conversations, chunks with pgvector), Redis (limits, locks, cache, queue)
 engine/users/         accounts, sessions, access, quotas, the audit log
 engine/bot_config.py, engine/llm.py    a bot's settings; the model client
```

Not imported by anything shipped ✓: `dev/` (lab bench), `bench/` and `evals/` (measuring), `scripts/` (things run by hand), `tests/`.

## A tutor turn

```
 POST /v1/bots/camillo_tutor/threads/{id}/messages                       engine/api/routes/chat.py
   sign-in, access, rate limit, quota, conversation lock                engine/api/deps.py
   the student's profile (grade, language) into the input               engine/tutoring/profile.py
   graph: guard_input → assistant → guard_output                        engine/agent/guarded.py
          assistant: search first → agent ⇄ tools → arithmetic check → fact check → (revise once)
                                                                        engine/agent/fact_checked.py
          output: hints, not answers                                    engine/tutoring/hints.py
   events → for_students (only the checked answer reaches a student)   engine/api/streaming.py
```

## Rules

| Rule | Why | Checked by |
| --- | --- | --- |
| `engine/` never imports `camillo/` | the engine stays a general bot builder; a second product must be able to use it | `test_boundaries.py` |
| Files are named by role, not by the step that built them | a reader finds "where is the fact check?" by name | `test_boundaries.py` |
| `engine/` top level holds only `bot_config.py` and `llm.py` | everything else has a folder with one job | `test_boundaries.py` |
| A bot is configuration, not code (`bots/*.yaml`) | a new bot needs no deploy; settings are validated on load (ADR 0007) | `bot_config.py` |
| Tutoring features are switched on per bot | they live in the engine for now (ADR 0049); a bot that doesn't turn them on never reaches them | the bot file's tests |
| Permissions are enforced in code, never by the model | a prompt is not an access control | `tests/engine/users/` |
| Every number comes from a results file | numbers in docs can be rerun | review; `CLAUDE.md` |

## Where a new thing goes

| New thing | Goes in |
| --- | --- |
| A bot | `bots/<id>.yaml` (or the builder in the web app) |
| A tool a bot can call | `engine/search/tool_registry.py`, or an MCP server in `engine/mcp_servers/` |
| A tutoring feature | `engine/tutoring/`, switched on by a field in the bot file |
| An API route | the router for its area in `engine/api/routes/` |
| A Camillo benchmark or eval set | `camillo/bench/`, `camillo/evals/` |
| An engine benchmark | `bench/` |
| A test | the folder in `tests/` that mirrors the code it tests |
| A decision | `docs/adr/NNNN-title.md` and a row in its README |
