# Architecture decision records

An ADR records one significant decision: the context, what was decided, the alternatives, and the consequences. Write one only for decisions that would be costly to reverse or that someone would reasonably question.

| ADR | Decision | Status |
|---|---|---|
| [0001](0001-chroma-as-vector-store.md) | Chroma as the vector store | Superseded by [0027](0027-pgvector-as-vector-store.md) |
| [0002](0002-local-embeddings-with-fastembed.md) | Local embeddings with fastembed (`bge-small-en-v1.5`) | Accepted |
| [0003](0003-recursive-chunking-1000-150.md) | Recursive character chunking, 1000 characters, 150 overlap | Accepted |
| [0004](0004-pin-all-dependency-versions.md) | Pin every dependency version | Accepted |
| [0005](0005-llm-provider.md) | OpenRouter as the LLM provider | Accepted |
| [0006](0006-product-counselling-study-assistant.md) | First product: a counselling study assistant | Accepted |
| [0007](0007-platform-bots-as-configuration.md) | Platform direction: bots defined by configuration, builder in Step 10 | Accepted |
| [0008](0008-human-approval-enforced-by-the-graph.md) | Human approval of side-effect tools, enforced by the graph | Accepted |
| [0009](0009-sqlite-checkpoints-and-summary-compaction.md) | SQLite for conversation state, with summarise-and-trim compaction | Accepted (threshold superseded by [0036](0036-token-budgets-real-counts.md)) |
| [0010](0010-hybrid-retrieval-with-reranking.md) | Cleaner parsing, hybrid retrieval and reranking; keep Chroma | Accepted |
| [0011](0011-graded-retrieval-and-answer-checking.md) | Graded retrieval inside a tool, and a fact check on final answers | Accepted |
| [0012](0012-evaluation-harness-with-langfuse.md) | Evaluation harness: golden dataset, layered scoring, Langfuse Cloud, a stronger judge | Accepted |
| [0013](0013-guardrails-around-the-agent.md) | Guardrails around the agent: input check, tool output as data, canary | Accepted |
| [0014](0014-reliability-cost-and-caching.md) | Reliability and cost limits; an exact cache instead of a semantic one | Accepted |
| [0015](0015-bot-builder-and-multi-tenancy.md) | Bot builder: LLM fills fields, code renders and checks, a human approves; one collection per bot | Accepted |
| [0016](0016-fastapi-with-server-sent-events.md) | FastAPI with Server-Sent Events; streamed tokens are a preview, the final event is the answer | Accepted |
| [0017](0017-react-frontend-themed-per-bot.md) | React frontend: one theme variable per bot, drafts shown as drafts, approvals as cards, no HTML from the model | Accepted |
| [0018](0018-authentication-authorization-quotas-audit.md) | Server-side sessions, per-bot grants, private conversations, daily quotas, hash-chained audit log | Accepted |
| [0019](0019-multi-agent-research-team.md) | Multi-agent research bots: planner, parallel researchers, writer, one review round; agents act with the user's permissions | Accepted |
| [0020](0020-bot-builder-as-a-service.md) | The bot builder as a service: checked uploads, a background job with resumable progress, review in the browser, no restart | Accepted |
| [0021](0021-improvement-loop-red-team-research-fix-verify.md) | Improvement loop: red team, research, engineer, architect; fixes limited to checked learned rules a person approves | Accepted |
| [0022](0022-error-analysis-per-bot-eval-sets.md) | Error analysis: each bot's eval set, failure modes and judges come from its own conversations, labelled by a domain expert | Accepted |
| [0023](0023-run-on-linux-codespaces-and-ci.md) | Run on Linux: Windows-only packages behind platform markers, a Codespaces dev container, tests in CI on every push | Accepted |
| [0024](0024-engine-and-camillo-folders.md) | Two folders: `engine/` (the bot builder, a Python package) and `camillo/` (the tutoring product); unused early steps archived | Accepted |
| [0025](0025-postgres-for-users-quotas-and-audit.md) | Postgres with a connection pool for users, sessions, quotas and the audit log; quota and audit writes made atomic | Accepted |
| [0026](0026-conversations-in-postgres.md) | Conversations (LangGraph checkpoints) in Postgres on their own pool, with a checked migration from SQLite | Accepted |
| [0027](0027-pgvector-as-vector-store.md) | Document chunks in Postgres with pgvector; exact search per bot, HNSW measured | Accepted |
| [0028](0028-data-lineage-and-incremental-ingestion.md) | Data lineage (file hashes, ingest runs) and incremental ingestion | Accepted |
| [0029](0029-redis-for-shared-limits-locks-and-cache.md) | Redis for rate limits (token buckets per student and bot), conversation locks and the search cache | Accepted |
| [0030](0030-build-queue-and-worker.md) | Bot builds through a Redis Streams queue to a separate worker; progress in Postgres, pub/sub to notify | Accepted |
| [0031](0031-scale-out-nginx-and-read-replica.md) | Three API copies behind nginx, a read replica for searches, renewed 15 s conversation locks; a hang under load fixed | Accepted |
| [0032](0032-api-v1-idempotency-and-signed-webhooks.md) | The API under /v1, idempotency keys for resent requests, signed webhooks to schools (Standard Webhooks) | Accepted |
| [0033](0033-textbook-ingestion-printed-pages-and-structure.md) | The tutor's textbook: text and math from the web pages, printed pages from the PDF, chunks cut by the book's structure; answer key never searched | Accepted |
| [0034](0034-roman-urdu-questions-search-in-english.md) | Roman Urdu questions: the agent writes its search query in the textbook's language; no new embedding model | Accepted |
| [0035](0035-lint-coverage-and-claude-code-hooks.md) | Lint and coverage in CI, Claude Code hooks (lint after edits, tests before stopping), honesty rules in CLAUDE.md | Accepted |
| [0036](0036-token-budgets-real-counts.md) | Token budgets on the model's real counts, tokens per agent in the audit log; summaries saved by the outer graph (they never were since Step 9) | Accepted |
| [0037](0037-thinking-and-model-choice.md) | Thinking and model choice measured on real outputs: the fact check keeps thinking (29 vs 20 of 30 real problems caught); the tutor keeps thinking (2% of a turn, no time saved); `thinking: hard_only` available per bot; cheaper models: the fact check stays on Haiku, glm-5.3-flash a candidate tutor (a third cheaper per turn, no measured loss on 60 questions), gpt-5-nano out | Accepted |
| [0038](0038-deterministic-arithmetic-check.md) | A deterministic arithmetic check before the model fact check: wrong sums send the draft back, no model call; known slips caught 0 → 2 of 3, 1 real answer flagged of 412 saved | Accepted |
| [0039](0039-search-as-a-workflow-step.md) | Search as a workflow step: for the tutor, code writes the query and searches before the agent's first call; agent calls nearly halved, the same pages found in turns, no time saved yet | Accepted |
| [0040](0040-exact-math-tool.md) | Exact math: a check_math tool (SymPy) solves the exercise and checks each worked step, with a parser that refuses anything but plain math; wrong solutions flagged 14/20 → 20/20 on a synthetic set; given to the tutor: answers that withhold the result 5/44 → 0/44 on live turns, +15% tokens | Accepted |
| [0041](0041-context-builder.md) | A context builder: the agent's prompt built in one place and fitted to a token budget, most useful first; turns left out are summarised next turn; Gemini's thought signatures kept; a 3,000 budget halved the agent's prompt on turns 5–8, pages found unchanged | Accepted |
| [0042](0042-trim-old-passages.md) | Trim old passages: earlier turns' search results keep only their passages' headings in the agent's prompt; the saved conversation keeps them whole; largest prompt about a fifth smaller, fewer summaries, pages found unchanged | Accepted |
| [0043](0043-minimal-learner-profile.md) | A minimal learner profile: grade and preferred language, set by code (never the model), read each turn into the context builder's "About the student"; first turns that show no language answered in Roman Urdu 0/16 → 16/16 for a Roman Urdu student; the student's own language wins over the profile | Accepted |
| [0044](0044-hints-not-answers.md) | Hints, not answers: a prompt rule, and an output check (code for exercises SymPy can read, a model otherwise) that rewrites a reply giving away the exercise's answer as a hint; answers given away 24/24 → 0/24 on 40 synthetic first messages; the check alone caught 24/24 with 0/16 false alarms | Accepted |
| [0045](0045-nothing-unchecked-on-screen.md) | Nothing unchecked on screen: students get only contentless progress and the final, checked answer, never draft tokens or the agent's steps (deny by default); admins still see the whole stream; draft or step events reaching a student 4,202 → 0, replaced text shown 23/40 → 0/40, first visible text 15.3 s → 25.7 s | Accepted |
| [0046](0046-tutor-bot-file.md) | The Camillo tutor as a bot file: every measured setting, trimming on and a 6,000-token context budget; a test keeps it equal to the benchmarks' stand-in; largest prompt under the budget, tokens per turn about 70% above the trimmed run, cause not yet split | Accepted |
| [0047](0047-math-on-screen.md) | Math on screen: the chat renders the tutor's LaTeX, italics and column sums itself, with no math library and never as HTML; saved answers with raw symbols 3/88 → 0/88 | Accepted |
| [0048](0048-student-accounts.md) | Student accounts: `add-student` creates a member, the learner profile and access to the tutor in one audited step; self sign-up waits for parental consent (Phase 3) | Accepted |
| [0049](0049-layout-by-role.md) | Code arranged by role (agent, search, ingest, storage, api, users, builder, quality, tutoring), the API split by area, tests mirroring the code, rules checked by a test; tutoring features stay in `engine/tutoring/` until a second product needs the engine without them | Accepted |
| [0050](0050-rename-lampus-to-camillo.md) | The tutoring product renamed from Lampus to Camillo; the Postgres names, the Redis prefix and past results files keep the old name so existing data still works | Accepted |

Statuses: **Proposed** (under discussion), **Accepted**, **Superseded by NNNN** (replaced by a later decision; the old record is kept, not edited).

## Template

Copy this into a new file named `NNNN-short-title.md`:

```markdown
# NNNN. Title

- Status: Proposed
- Date: YYYY-MM-DD
- Step: N

## Context

What problem or force makes a decision necessary.

## Decision

What we chose.

## Alternatives considered

Each option and why it was not chosen.

## Consequences

What becomes easier, what becomes harder, and when to revisit.
```
