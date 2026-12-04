# 0041. A context builder with a token budget

- Status: Accepted (built, tested and measured)
- Date: 2026-12-01
- Step: Camillo Phase 2, Step 15d (course topic 39, context engineering)

## Context

The agent's prompt was put together inside the Step 7 agent node: the system prompt, the summary, every saved message, and one or two instructions appended at the end. Nothing limited its size except the Step 13 summary. That summary runs at the start of a turn, so it can't stop a single turn from growing: each extra search, and each revision after a failed fact check, adds to the prompt.

The plan also wants the tutor to know about the student (level, current lesson), and that has to have a place in the prompt and a share of its size.

## Decision

`engine/context.py`, `build_context(system_prompt, messages, budget, summary=, student=, instructions=)`. It builds the prompt from named parts and fits them to a token budget, most useful first:

1. the system prompt: always;
2. this turn (the question, this turn's searches and passages) and the turn's instructions ("already searched", a failed fact check): always;
3. the student: level and current lesson, if it fits. It is empty until Phase 4 has student profiles;
4. the summary of the earlier conversation, if it fits;
5. earlier turns, newest first, each one whole, while they fit. Once one doesn't fit, older ones stay out too, so the conversation has no gaps.

In the prompt the parts keep their natural order: system prompt, student, summary, earlier turns (oldest first), this turn, the turn's instructions last.

- **Whole turns only**, so a tool call is never separated from its result (the API rejects that).
- **Nothing is lost for long.** A turn left out is still saved. The agent records how many it left out (`earlier_turns_left_out`), and the next turn's summary step (`make_compact`) summarises them even under its own limit.
- **Sizes are estimates** at 2 characters per token. That errs high for English (3.0 measured) and Roman Urdu (2.1) (`engine/token_usage.py`), so the real prompt stays under the budget. Tool definitions aren't counted.
- **A setting per bot**, `context_budget_tokens`. None (the default) means no limit, which gives the same prompt as before. **No bot sets it yet**: the budget for the tutor waits for the measurement.
- The Step 7 agent node now calls the builder. Every graph that uses it (the guarded tutor, the study assistant) builds its prompt in one place.

Two changes came from moving the benchmarks to Gemini's free tier (OpenRouter credit had run out):
- `engine/llm.py`:
  - `LLM_API_KEY` is used for another server;
  - OpenRouter's own fields (`models`, `reasoning`) are sent only to OpenRouter;
  - `GeminiChat` keeps Gemini's thought signature on each tool call and sends it back. Gemini 3 and newer reject a tool call in the current turn without one (a 400, reproduced in the Codespace). LangChain's OpenAI client drops it. Code-written calls (the Step 15b search) get Google's documented value `skip_thought_signature_validator`.
- `engine/token_usage.py`: Gemini's OpenAI-compatible endpoint leaves thinking out of the output count and reports it only in the total (a one-word reply: 1 output token, 98 in total). The gap is now counted as hidden thinking.

## Measured

The 8-turn conversation in each language, on Haiku 5.5 through OpenRouter, run on 2026-12-02 (`camillo/bench/results/tokens_conversation.json`, runs `before-15d` and `budget-3000`):

```
python -m camillo.bench.bench_tokens conversation before-15d
python -m camillo.bench.bench_tokens conversation budget-3000 --budget 3000
```

The 3,000 is a starting point below the largest prompt, not a tuned value.

| | English: no budget | English: budget 3,000 | Roman Urdu: no budget | Roman Urdu: budget 3,000 |
| --- | --- | --- | --- | --- |
| Agent prompt, turns 5–8 (real tokens, summed) | 18,978 | 10,000 | 18,487 | 9,829 |
| Largest agent prompt | 6,469 | 2,577 | 6,575 | 3,113 |
| All tokens in the 8 turns (summaries included) | 94,614 | 91,740 | 119,211 | 93,566 |
| Summaries made | 2 | 6 | 3 | 5 |
| Turns whose search found the answering page | 6/8 | 6/8 | 5/8 | 6/8 |

- **The agent's prompt about halves** from turn 5 on (−47% in both languages), and stops growing: no prompt was over 3,113 tokens.
- **The whole conversation saves much less:** −3% in English, −22% in Roman Urdu. Two reasons:
  - Most of a turn's tokens are not the agent's prompt; the search, the fact check and the summary are.
  - The budget makes the summary run on almost every turn (6 instead of 2), and each summary is a model call.
- **Pages found are unchanged** (one turn's difference in Roman Urdu is noise). Turns 2 and 3 miss their page in every run and both languages, which is retrieval, not the prompt.
- **What 3,000 really means:** one turn's passages are about 3,000 estimated tokens on their own, so at this budget the agent sees almost no earlier turn whole, only the summary. It left out 1 earlier turn on nearly every turn.
- **The budget is in estimated tokens.** One real prompt went over it (3,113, Roman Urdu turn 4): the tool definitions aren't counted.
- **One run of 8 turns per language.** The Roman Urdu total is the noisiest number: the "before" run had one turn of 29,491 tokens that searched three times. Treat the totals as hints; the drop in the agent's prompt is large and consistent across turns.

Before credit came back, the runs were tried on Gemini's free tier. They failed on their first turn with the Gemini 400 above. After the fix, `gemini-3.6-flash` hit its free-tier limit: **20 requests a day** per project (Google's 429 error), far fewer than the blog figures (about 1,500) that led us to try it.

**Tested** (`tests/test_context.py`, 7 tests; `tests/test_gemini.py`, 3 tests):
- the budget is kept;
- the oldest turns go first;
- every tool call keeps its result;
- the system prompt and this turn always go in;
- the student goes before the summary;
- turns left out are summarised on the next turn;
- the agent node sends the fitted prompt and leaves the saved conversation whole;
- Gemini signatures are kept, and code-written calls get the documented value.

## Consequences

- **The prompt is built in one place.** Adding the student's profile in Phase 4, or trimming old passages in Step 15e, is a change to one function.
- **Until a budget is set, nothing changes for any bot.**
- **The risk not measured:** a budget too small leaves out turns a follow-up question needs ("and the second one?"). They reach the summary one turn later, as prose without the passages. At 3,000 that happens on almost every turn. The 8 benchmark questions are independent, so the run shows the token saving and that pages are still found, but not this. A follow-up test belongs in the Phase 3 golden set.
- **For the tutor:** the budget works as a cap on the agent's prompt, but 3,000 is too tight to keep earlier turns. With Step 15e's trimming, an earlier turn is a few hundred tokens instead of about 3,000, so a budget can keep several of them. The budget for the Camillo tutor is chosen with trimming on, when the tutor's bot file is written; the combination isn't measured here.
- **Gemini's free tier** is too small for these benchmarks (20 requests a day on gemini-3.6-flash). `GeminiChat` stays useful for a paid key. A streamed reply keeps no signature and is sent back with the documented value, which Google says may make tool use worse. The benchmarks don't stream.
