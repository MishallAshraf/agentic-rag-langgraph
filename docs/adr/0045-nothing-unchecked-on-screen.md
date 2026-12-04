# 0045. Nothing unchecked on screen: students see only checked answers

- Status: Accepted (built, tested and measured)
- Date: 2026-12-02
- Step: Camillo Phase 2, Step 16 and "Student view" (course topic 61, guardrails)

## Context

The API streams a turn to the browser as it happens (Step 12, `stream_turn` in `engine/api.py`):
- the answering model's tokens, as it writes them;
- a status event for each step: the input check, each search with its query, each tool result, the fact check, the output check;
- a final `done` event with the answer that passed every check.

The checks read the whole answer, so they run after it has streamed. A draft the fact check rejects, or one the hint check (ADR 0044) rewrites, has already been on the student's screen. The saved conversation is clean, because the failed draft is removed from it (`check_answer` in `engine/step7_agent.py`). Only the live stream leaks it.

For an admin trying a bot, the stream is the point: it shows how the answer was made. A student should see only checked text.

## Decision

**A student's stream is filtered** (`for_students` in `engine/api.py`). It applies to every user who isn't an admin, on new messages and on approvals. A student receives:
- `status: received`, at once, as before;
- at most two progress events with no content: `status: working` (searching, tools, the input check) and `status: checking` (the fact check, the output checks);
- `done`, the answer that passed every check, with its sources; `error`; and `approval`.

Nothing else is passed on: no tokens, no search queries, no tool names. **Deny by default:** an event added to the stream later is held back from students until it is added to the list. Admins still get the whole stream. The frontend shows the two progress events as "Working on the answer" and "Checking the answer" (`frontend/src/steps.ts`), and the answer appears in one piece.

**"Sentence by sentence, each checked"** (the product plan's other option) was not chosen. The fact check and the hint check both judge the whole answer: whether it is supported by the passages, and whether it ends at the exercise's result. Checking sentence by sentence would need different checks, so it is left for later.

**A revision no longer mentions the draft.** When the fact check sends a draft back, the agent is now told that the user never saw it and must not mention a previous answer, a mistake or a check. Step 15f saw "Pichle jawab mein ghalti thi" ("the previous answer had a mistake") in 1 of 120 answers.

## Measured

`python -m camillo.bench.bench_stream live student-view`, on `camillo/evals/hint_set.jsonl` (40 first messages, English and Roman Urdu, **synthetic**, ADR 0044).
- **Setup:** each message is the first turn of a new conversation through the tutor as configured after ADR 0044: search first, the fact check, `check_math`, the hint rule and the hint check. Haiku 5.5, 2026-12-02.
- **How it is streamed:** by the API's own `stream_turn`, every event timed from the send, 3 turns at a time.
- **Before:** what every user got until now.
- **After:** the same recorded events passed through `for_students`, so both views come from one run.

Results are in `results/stream.json`, the events in `camillo/bench/cache/stream_student-view.json`.

| | Before | After (student) |
| --- | --- | --- |
| **Draft or step events reaching a student** (tokens, and status events that show the agent's work), 40 turns | **4,202** | **0** |
| **Turns where text on screen was later replaced** (a streamed draft that is not the final answer) | **23/40** | **0/40** |
| **Wait before the first visible text**, median | **15.3 s** (first draft token) | **25.7 s** (the checked answer) |
| Wait before the first visible text, 90th percentile | 22.4 s | 36.2 s |

- **What students saw that the checks later replaced.** In all 23 turns, the fact check rejected the first draft after it had streamed in full (300–1,350 characters), and a second answer replaced it. Before, a student read a whole answer that then vanished. The hint check rewrote none of the 40 (the prompt rule, ADR 0044, had already kept the answers out).
- **The cost is the wait.** A student now sees nothing but two progress lines until the whole answer has been written and checked: a median of 9.4 s longer per turn (2.9–30.7 s). Turns whose draft was revised take longest (median 28.5 s against 20.6 s for the others), because the student waits for both answers.
- **Final answers that mention a draft:** 0/40 after the revision instruction. It was 1 in 120 before (ADR 0043), so 0 in 40 cannot show a change. It is a hint only.
- One run of 40 turns; seconds vary with OpenRouter's load.

**Tested** (`tests/test_student_view.py`, 3 tests):
- A student signs in through the real API. A stand-in turn streams a draft, the fact check removes it, and a second answer passes. The student's stream has no tokens and no trace of the draft, and ends with the final answer.
- An admin running the same turn still gets the draft and the steps. That proves the draft really was in the stream.
- `for_students` holds back an event it doesn't know, and sends each progress event once.

## Consequences

- **The wait is the main cost:** a median of about 26 s to the first text, against 15 s. It falls with a faster first answer (a smaller model, fewer revisions) or with checks that run as the answer is written. The fact check rejected 23 of 40 first drafts here, so it is also the first thing to look at for speed.
- **Admins see everything; students see only checked text.** "Student" today means "not an admin". Phase 3 replaces this with roles per school (`teacher` will want the admin view of their own students' turns).
- **The saved conversation was already clean.** Failed drafts are removed from it, and replaced answers are swapped in `guard_output`. So reloading a conversation shows the same as the live stream now does.
- **Not yet measured in a browser:** the measure is on the event stream the browser receives, not on the page. A student-account check in the web app comes with the "Student accounts" step.
