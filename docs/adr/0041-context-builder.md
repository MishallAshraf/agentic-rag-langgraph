# 0041. A context builder with a token budget

- Status: Accepted (built and tested); the before → after number is not measured yet
- Date: 2026-12-01
- Step: Lampus Phase 2, Step 15d (course topic 39, context engineering)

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

**Not measured.** The planned number is:
- the agent's prompt tokens per turn,
- total tokens per turn,
- whether each turn's search found the answering page,

on the 8-turn conversation in each language (`python -m lampus.bench.bench_tokens conversation <label> [--budget N]`). The comparison is no budget against a budget of 3,000 estimated tokens. The 3,000 is a starting point below today's largest prompt, not a tuned value.

Both runs failed on their first turn with the Gemini 400 above. After the fix, `gemini-3.6-flash` hit its free-tier limit:
- **20 requests a day** per project, from Google's 429 error;
- far fewer than the blog figures (about 1,500) that led us to try it.

The runs wait for OpenRouter credit or a paid Gemini key. They should run together with Step 15e and the live check_math turns (ADR 0040).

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
- **The risk to measure:** a budget too small leaves out turns a follow-up question needs ("and the second one?"). They reach the summary one turn later, as prose without the passages. The 8 benchmark questions are independent, so the planned run can show the token saving and whether pages are still found, but not this. A follow-up test belongs in the Phase 3 golden set.
- **Gemini's free tier** is too small for these benchmarks (20 requests a day on gemini-3.6-flash). `GeminiChat` stays useful for a paid key. A streamed reply keeps no signature and is sent back with the documented value, which Google says may make tool use worse. The benchmarks don't stream.
