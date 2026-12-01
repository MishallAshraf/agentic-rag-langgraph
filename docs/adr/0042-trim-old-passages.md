# 0042. Trim old passages from the agent's prompt

- Status: Accepted (built and tested); the before → after number is not measured yet
- Date: 2026-12-01
- Step: Lampus Phase 2, Step 15e (course topic 39, context engineering)

## Context

Every tutor turn searches the textbook, and each search result is a few passages of about a thousand characters each. All of it stays in the conversation. From the second turn on, the agent re-reads every earlier turn's passages, though it needs only this turn's.

The cost of this grows with every turn. In Step 13's 8-turn conversation, the agent's prompt grew from 789 to 4,052 real tokens by turn 4, before the summary cut it back (`results/tokens_conversation.json`, the "before" run).

The earlier answers already say what the passages said, with page citations. A passage needed again can be searched again.

## Decision

In `engine/context.py` (the Step 15d builder), `trim_passages()` replaces a search result from an earlier turn, in the prompt, with:
- a note: "Passages from an earlier turn, left out to save space. Search again if you need their text:";
- the passages' headings, e.g. "[1] Prealgebra 2e, page 123".

So the earlier answers' citations still point at something.

- **This turn's passages are never trimmed.** The answer and the fact check need them.
- **Only the prompt changes.** The saved conversation keeps every passage, for the audit trail and Step 15d's summary.
- **Only passage tools are trimmed:** `search_knowledge`, `search_course_material`, `search_documents` and `read_page`. A short result such as check_math's is kept, and so is any result the note wouldn't make shorter.
- The Step 9 data marking (`<tool_output>`) is kept on the trimmed text.
- A setting per bot, `trim_old_passages`, off by default. **No bot turns it on yet:** that waits for the measurement.

## Measured

**Not measured.** The planned number is the agent's prompt tokens per turn by turn 5 of the 8-turn conversation, in each language, on the same model as the "before" run:

```
python -m lampus.bench.bench_tokens conversation trimmed --trim
```

It also checks whether each turn still finds its page. The run waits for model credit, for the same reason as ADR 0041 (Gemini's free tier: 20 requests a day). It should run with Step 15d's runs.

**Tested** (`tests/test_context.py`, 5 new tests):
- earlier passages keep only their headings, with the data marking;
- this turn's passages are whole;
- earlier answers keep their citations;
- the saved messages are untouched;
- with passages of 1,000 characters (an illustrative size), the prompt grows by under a third as much per turn as without trimming;
- other tools are left alone;
- through the Step 7 graph, a bot with `trim_old_passages` sends headings, and its saved conversation keeps the passages.

## Consequences

- **A follow-up question about an earlier passage** ("what did the example on that page say?") needs a new search. The tutor searches first anyway (Step 15b), so the cost is a search the turn would usually run. Whether answers stay as good is a Phase 3 golden-set question; the planned token run can't show it.
- **Smaller prompts mean the Step 13 summary runs later**, and the Step 15d budget leaves out fewer turns.
- **The headings depend on `search_graph.py`'s output format.** A test builds results in that shape, but it doesn't call the real search.
