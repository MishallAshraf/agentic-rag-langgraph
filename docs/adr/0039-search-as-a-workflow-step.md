# 0039. Search as a workflow step: code searches before the tutor's first call

- Status: Accepted
- Date: 2026-12-01
- Step: Camillo Phase 2, Step 15 (course topic 39, context engineering)

## Context

The tutor searches its textbook for every math question; its prompt tells it to. So the agent's first call in a turn did one predictable thing. It read the system prompt and the question, reasoned, and asked for `search_knowledge` with a query. Step 13 counted about 2.4 agent calls per turn. The product plan asks for this step to be done by code: "the model explains, code decides what it needs to see."

The query matters. Step 12 (ADR 0034) found that Roman Urdu questions must be searched in English, the textbook's language: 25 of 30 pages found with the agent's English query, 13 with the raw question.

## Decision

A bot setting, `search_first` (default off), in `engine/search_first.py` and the Step 7 graph:

```
start_turn -> search_first -> tools -> agent -> ...      (instead of start_turn -> agent)
```

- **The query.** For a bot whose knowledge has a language, one small structured call writes it in that language: 2 to 5 words naming the topic, like a section title. The call has no thinking and sees the student's last two messages, so a follow-up keeps its topic. If the call fails, the question itself is the query. Without a language, the question is the query and no model is called.
- **The search** runs through the graph's tool node, so its output is marked as data and the fact check sees it as a source, as before.
- **The agent** is told the textbook was already searched and to search again only if the results don't cover the question. It still can.
- `search_first` is on for the Camillo tutor (`camillo/bench/bench_tokens.tutor_bot`).

## Measured

**Retrieval on its own** (`bench_roman_urdu first_queries`, then `run --skip-models`; the Step 12 benchmark, rerank, top 5, `results/roman_urdu.json`):

| Query written by | Roman Urdu (of 30) | English (of 30) |
| --- | --- | --- |
| The agent, with the language hint (before) | 25 | 27 |
| Code, first wording (more detail) | 26 | 24 |
| Code, topic-name wording, no thinking | 22, then 24 in a second run | 25, 25 |
| Code, topic-name wording, thinking | 24 | 25 |
| The raw question (Step 11/12) | 13 | 24 |

- **How the wording was chosen.** The first wording was changed once, after its English misses were read: it added detail ("comparing decimals place value") where the agent named the topic ("comparing decimals"). This tuning was done on the benchmark questions themselves.
- **Run-to-run noise.** The same setup moved by 2 between runs.
- **Thinking.** It found no more pages, so the writer runs without it.
- **Against the agent.** Code-written queries found 1–2 fewer pages than the agent's: in English 24–25 against 27, across four tries. With 30 questions that's a hint, not a result.

**Whole turns** (`bench_tokens turns before-search-first --agent-searches` and `turns search-first`; the Step 13 questions, 30 per language, one turn each, through the guarded graph; `results/tokens_per_node_before-search-first.json` and `..._search-first.json`). The two runs ran at the same time on the Codespace, so their seconds compare only roughly.

| Per 30 turns | English: before → after | Roman Urdu: before → after |
| --- | --- | --- |
| Agent calls | 72 → 40 | 73 → 38 |
| Agent tokens | 120,300 → 93,557 | 131,622 → 91,378 |
| Query-writer calls and tokens | – → 30 calls, 12,977 | – → 30 calls, 13,168 |
| Agent and query writer together | 120,300 → 106,534 (−11%) | 131,622 → 104,546 (−21%) |
| Turns whose searches returned the page that answers the question | 23 → 24 | 23 → 24 |
| Searches made | 31 → 30 | 32 → 30 |
| Tokens per turn, median | 9,281.5 → 8,764 | 8,662.5 → 8,577 |
| Seconds per turn, median | 15.4 → 17.25 | 14.8 → 15.15 |
| Seconds in the agent and query writer | 167 → 172.3 | 214.4 → 199.7 |

What this shows:
- **Fewer calls and tokens:** agent calls fell 45–48%, and the agent's tokens with the query writer's fell 11–21%.
- **Pages still found:** in real turns the searches found the answering page as often as before (24 against 23 of 30, in each language). The search grader retries a weak query, which covers the small loss seen in the retrieval-only benchmark.
- **The agent rarely searched again:** 30 searches in 30 turns.
- **No time saved yet.** The query writer is a model call too (about 1.7 s each), made one after another, about what the agent's first call took. Seconds per turn moved up in English and stayed level in Roman Urdu. Both runs shared 2 CPUs, so this isn't a measured slowdown, but it isn't a gain either.

## Consequences

- **The decision.** The tutor searches first: fewer calls and tokens, the same pages found in its turns.
- **Next, to save time as well:** write the query at the same time as the input check, as the difficulty check does (ADR 0037). The search can then start the moment the check passes. That needs one more measured run.
- **Other bots.** Bots that don't search on every message (a help desk with small talk) should leave `search_first` off.
- **The query writer's prompt** is tuned to a math textbook's section titles. A bot over other material may need its own wording, measured the same way.
