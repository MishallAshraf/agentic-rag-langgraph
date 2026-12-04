# 0042. Trim old passages from the agent's prompt

- Status: Accepted (built, tested and measured)
- Date: 2026-12-01
- Step: Camillo Phase 2, Step 15e (course topic 39, context engineering)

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
- A setting per bot, `trim_old_passages`, off by default. The measurement below supports turning it on for the tutor; the Camillo tutor has no bot file yet (it runs as the benchmark's stand-in), so it is turned on when that file is written, together with ADR 0041's budget.

## Measured

The 8-turn conversation in each language, on Haiku 5.5 through OpenRouter, run on 2026-12-02 right after ADR 0041's "before" run (`camillo/bench/results/tokens_conversation.json`, runs `before-15d` and `trimmed`):

```
python -m camillo.bench.bench_tokens conversation trimmed --trim
```

| | English: before | English: trimmed | Roman Urdu: before | Roman Urdu: trimmed |
| --- | --- | --- | --- | --- |
| Agent prompt, turns 5–8 (real tokens, summed) | 18,978 | 17,357 | 18,487 | 17,750 |
| Largest agent prompt | 6,469 | 4,969 | 6,575 | 5,339 |
| All tokens in the 8 turns (summaries included) | 94,614 | 87,407 | 119,211 | 95,207 |
| Summaries made | 2 | 0 | 3 | 1 |
| Turns whose search found the answering page | 6/8 | 6/8 | 5/8 | 6/8 |

- **The prompt grows more slowly:** about 450–600 tokens a turn with trimming (English 1,759 → 4,969 over 7 turns), against about 1,100–1,600 before the first summary (English 1,944 → 6,469 over 4 turns). The largest prompt is about a fifth smaller.
- **Turns 5–8 are only 4–9% smaller**, because trimming also delays the summary. Before, the summary cut the prompt back at turns 5–6; trimmed, the English conversation was never summarised, and the Roman Urdu one only at turn 8. So the saving is in summaries not made and a slower-growing prompt, not in a smaller prompt on any one late turn.
- **All tokens:** −8% in English, −20% in Roman Urdu. As in ADR 0041, the Roman Urdu "before" had one turn that searched three times (29,491 tokens), so that total is noisy.
- **Pages found are unchanged.** Turns 2 and 3 miss their page in every run (retrieval, not the prompt).
- **One run of 8 turns per language:** hints, not proof. No follow-up question in this set needs an earlier passage, so the cost of a new search for one is not measured.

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
