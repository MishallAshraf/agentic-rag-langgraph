# 0036. Token budgets on the model's real counts; summaries saved by the outer graph

- Status: Accepted
- Date: 2026-11-29
- Step: Camillo Phase 2, Step 13 (course topics 13 and 10)

## Context

Camillo students write Roman Urdu, which tokenizers split into more pieces than English. The engine decided when to summarise a conversation (ADR 0009) by estimating the history at 4 characters per token (LangChain's `count_tokens_approximately`). Step 13 measured what things really cost on Claude Haiku 5.5, through OpenRouter.

**One question** (`camillo/bench/bench_tokens.py count`, `results/tokens.json`):

- English: 2.99 characters per token. The estimate counts 17% too few.
- Roman Urdu: 2.11 characters per token. The estimate counts 41% too few.
- Roman Urdu costs 1.39x the tokens of the same 30 questions in English.

**One whole tutor turn** (`turns`, `results/tokens_per_node.json`; 30 one-turn conversations per language through the guarded graph, search cache off):

| | English | Roman Urdu |
| --- | --- | --- |
| Tokens per turn, median | 9,021 | 8,950 |
| Seconds per turn, median | 12.2 | 13.3 |
| Tutor's answers and searches (`agent`) | 41.9% of tokens | 44.8% |
| Search grader (`grade`) | 25.4% | 22.9% |
| Fact check (`check_answer`) | 22.1% | 21.6% |
| Input check (`guard_input`) | 10.6% | 10.7% |
| Answer length, median output tokens | 326 | 419.5 |
| Turns where a failed fact check made the tutor answer again | 11 of 30 | 14 of 30 |

The question is about 0.2% of a turn, so its higher cost in Roman Urdu barely matters. The difference shows up in the output: Roman Urdu answers are about 29% longer. Output is written one token at a time (decode), so that costs time: the `agent` node spent 193 s against 148 s over 30 turns. This split is now recorded per node for every turn (`engine/token_usage.py`, in the audit log's `nodes` detail).

**Two findings while measuring:**

1. **The fact check thinks.** Its verdict is about 15 visible tokens, yet it wrote a median of 421–509 output tokens per turn. Replaying captured checks through OpenRouter showed the reason: Haiku 5.5 reasons before answering by default, reported as `reasoning_tokens`. That was 362–412 on a check that found a problem, and 129–141 on one that passed. With reasoning turned off, each check cost 15 tokens. But it also passed an answer that the reasoning check had flagged in 3 of 3 tries (an unsupported hint about 23/7) in 2 of 2 tries. A sample this small is a hint, not proof.
2. **Summaries were never saved.** Since Step 9, the agent graph runs as a subgraph inside the guardrails. A subgraph's `RemoveMessage` updates don't reach its parent's state; a three-turn toy graph confirmed this. So the summary shortened the agent's prompt for one turn, but the saved conversation kept every message, and the summary was redone on every turn after the threshold.

## Decision

1. **Summarise on the model's real counts.** `prompt_tokens()` in `engine/token_usage.py` takes the latest reply that reports usage. Its input plus output tokens are exactly the prompt size up to that point (system prompt, summary, tool schemas and history). Only the messages after it, usually the new question, are estimated, at 2 characters per token, which errs high for both languages. A conversation is summarised when the agent's next prompt would exceed `SUMMARISE_ABOVE_TOKENS = 6000` real tokens. Before, English tutor conversations were first summarised at turn 5, and the largest agent prompt in that run was 4,324 real tokens. 6,000 is a round number above that, not tuned. A bot can set its own budget with `summarise_above_tokens` (at least 1,000).
2. **Summarise in the outer graph.** The guarded graph (`engine/step9_agent.py`) now runs `summarise` before `guard_input`. The Step 7 agent inside it no longer summarises (`summarise=False`). Used alone, as in `step7_agent.py`, it still does.
3. **Leave the fact check's reasoning alone for now.** Turning it off saves about 400 tokens and a few seconds per turn, but in the replay it missed a real problem. When to think is Step 14's topic (thinking budgets, topic 14). That step measures fact-check accuracy with reasoning on, off and capped before changing it.

## Results

One 8-turn conversation per language, the first 8 questions asked in the same thread (`conversation before` and `conversation after`, `results/tokens_conversation.json`):

| | English before → after | Roman Urdu before → after |
| --- | --- | --- |
| Messages saved after turn 8 | 32 → 8 | 32 → 8 |
| Summary calls in 8 turns | 4 → 1 | 4 → 3 |
| First summary at turn | 5 → 7 | 5 → 5 |
| Largest agent prompt (first call of a turn) | 4,324 → 5,958 | 4,882 → 4,953 |

- The saved conversation now shrinks after a summary. Before, it grew by 4 messages every turn.
- English is summarised later now, and Roman Urdu at the same turn. Both are measured on the same real budget, and Roman Urdu turns are bigger, so they reach it sooner. With the old estimate, both started at turn 5.
- Total tokens over the 8 turns went from 129,965 to 116,346 for English and from 140,869 to 163,695 for Roman Urdu. These totals aren't a result. Turn 4 (ordering fractions) alone ranged from 24,906 to 43,738 tokens depending on how many searches the agent retried. One conversation per language can't separate that noise from the change.

Tests: `tests/test_token_budget.py`, 11 tests, no database.
- They check tokens per node, real-count prompt sizes and summarising thresholds.
- One test runs the guarded graph for 4 turns with scripted replies. It checks that the summary runs once (turn 3) and that the saved conversation loses turn 1. It fails on the old graph.
- All 140 tests pass.

## Alternatives considered

- **Use the estimate, with a different number of characters per token for Roman Urdu.** That needs a language detector, and it is still a guess. The model's own count is free and exact.
- **Use LangChain's `count_tokens_approximately(..., use_usage_metadata_scaling=True)`.** It scales the whole estimate by the ratio of the last reply's tokens to the estimate of the messages before it. That ratio includes the system prompt and the tool schemas, which aren't in the message list. So it overcounts, and the overcount grows the smaller the history is.
- **Count with the provider's token-counting endpoint before every turn.** It's an extra network call per turn for a number the last reply already gave.
- **Turn the fact check's reasoning off now.** Rejected for the reason in Decision 3.

## Consequences

- Budgets are in real tokens everywhere: per node in the audit log, and per bot for summaries. A school's cost per student can be reasoned about in the same unit.
- Long conversations now actually shrink in Postgres, and stop paying for a summary call on every turn.
- Roman Urdu conversations still summarise often: 3 times in 8 turns. Each turn adds about 1,500–2,000 tokens, and keeping the last two turns plus a new one soon passes 6,000 again. The tutor bot's yaml (Step 15) should set its own budget from a longer conversation run.
- Supersedes the threshold in ADR 0009, a history estimate of 4,000 tokens. The rest of ADR 0009 (summarise and trim, keep the last two turns) stands.
- Revisit when a model with a different tokenizer becomes the default: the 2-characters rule only matters for the few messages after the last counted reply.
