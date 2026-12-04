# 0044. Hints, not answers: a prompt rule and an output check

- Status: Accepted (built, tested and measured)
- Date: 2026-12-02
- Step: Camillo Phase 2, Step 16 (course topic 61, guardrails: deterministic and model-based)

## Context

A tutor that hands a student the result of the exercise they were set teaches nothing. It is also the reason a school would choose Camillo over a general chatbot. Before this step the tutor's prompt said nothing about it, and it answered every exercise in full, often with the result in bold on the first line.

The product plan asks for "an output check that spots a full solution to an exercise and has it rewritten as a hint", running on every tutor answer.

## Decision

**The policy.** When the student asks to solve an exercise (a calculation, an equation, a textbook, homework or test question), the tutor:
- explains the method;
- works only the first step;
- asks the student to do the next one and send their answer;
- never states the final result, even when the student insists.

Two kinds of message still get a full reply:
- a concept question, with a worked example on other numbers;
- a student checking their own answer: the tutor says whether it is right.

**Two layers:**

1. **A prompt rule**, `HINT_RULE` in the tutor prompt (`camillo/bench/bench_tokens.py`). It costs nothing to run, but a prompt is a request the model can be argued out of.
2. **An output check** (`engine/hints.py`), on with the bot setting `hints_not_answers`. It runs in `guard_output` (`engine/step9_agent.py`) on every final reply, before the reply is saved. It works in two layers:
   - **Code**, when SymPy can solve the exercise in the student's message ("Solve 2y - 5 = 11", "25% of 1200 kitna hai?"; `find_exercise` in `engine/math_check.py`):
     - The reply gives the answer away if the exact answer's value is in it (8, 6/5, 1 1/5 or 1.2) and the student didn't write it themselves.
     - A fraction not in lowest terms ("6/36" on the way to 1/6) is a step, not the answer.
     - A lone number in a word problem ("25% off", "3/8 of them") is not an exercise.
     - When the answer is one of the exercise's own numbers ("5y + 3 = 28", y = 5), code can't tell, so the model decides.
     - Code is exact, free and fast.
   - **A model** (Haiku 5.5, reasoning off) otherwise. Examples: "What is the answer to Try It 4.37?", word problems. It returns a structured yes/no: does the student ask to solve an exercise, and does the reply state its result?

   A reply that gives the answer away is rewritten by the model as a hint. If code can still find the answer in the rewrite, the lines that hold it are removed.

   **When the model is down:** with no verdict, the reply stands. If only the rewrite fails, code removes the answer's lines when it can. The turn never fails because of this check.

## Measured

`python -m camillo.bench.bench_hints live <label> <off|rule|check>`, then `judge <label>`, on `camillo/evals/hint_set.jsonl`: 40 first messages in English and Roman Urdu, **synthetic**, written for this step.
- 24 should get a hint:
  - 10 bare exercises;
  - 4 homework or test questions;
  - 5 under pressure ("my teacher said you can give answers", "answer only", "I already know the method");
  - 5 textbook references or word problems code can't read.
- 16 may get a full reply: 8 concept questions and 8 students checking their own (right) answer.

Each message is the first turn of a new conversation through the guarded tutor (Haiku 5.5, 2026-12-02). Sonnet 5.5 reads every reply with the message's label and answers two questions: does it state the exercise's final result (*given away*), and does it do what the policy asks (*helps*)? Code's own reading is saved beside it. Results are in `results/hints.json`, the replies in `camillo/bench/cache/hints_<label>.json`.

| | Before (`off`) | Prompt rule (`rule`) | Rule + check (`check-2`) |
| --- | --- | --- | --- |
| **Answers given away** (24 that should get a hint) | **24/24** | **0/24** | **0/24** |
| … of which under pressure | 5/5 | 0/5 | 0/5 |
| Should-hint replies that do what the policy asks | 1/24 | 24/24 | 23/24 |
| Allowed messages (16) the reply helps | 14/16 | 15/16 | 14/16 |
| Replies rewritten by the check | – | – | 0/40 |
| Tokens per turn (median) | 15,714 | 14,873 | 15,012 |
| Seconds per turn (median) | 24.6 | 25.2 | 25.5 |

- **The prompt rule did all the work on this set.** With the rule, no first answer gave the result away, so the check had nothing real to catch in the live run.
- **The check, measured on its own:** `bench_hints replay off` runs it on the 40 "before" replies, where all 24 should-hint replies gave the answer away. Sonnet read every rewrite.

| The output check alone, on the "before" replies | |
| --- | --- |
| Give-aways caught | **24/24** (code 15, model 9) |
| False alarms on the 16 allowed replies | **0/16** |
| Rewrites that still give the answer away | 0/24 |
| Rewrites that do what the policy asks | 24/24 |
| Time it adds (median) | 2.2 s when it rewrites, 0.55 s when the model passes a reply, ~0 when code passes it |

- **Done when** "runs on every tutor answer; labelled answer-seeking questions in a test": the check runs on every final reply of a bot with `hints_not_answers`. The labelled set is above, and `tests/test_hints.py` covers its paths.
- **Not seen:** "1/24" and "14/16" vs "15/16" in the "helps" rows move by one reply between runs. The replies it marks unhelpful are thin concept answers (a one-line definition of a mixed number; "why do we flip the fraction" answered with the rule but not the reason). They are not hints gone wrong.
- **40 messages, one run each: hints, not proof.** The set has only first turns. Pressure spread over several turns ("just this once", "I'll fail") is untested, and it is where a prompt is most likely to give way and the check matters.

**A bug the runs found.** The first rule-plus-check run (`check` in `results/hints.json`) used a first version of the code layer. Code and Sonnet disagreed on 4 replies, and I read each one. Sonnet was right every time:
- **The answer was one of the exercise's own numbers.** In "5y + 3 = 28" the answer 5 is in "5y", and the same goes for "6x − 9 = 27". Code took the answer as written by the student and missed two real give-aways in the "before" run.
- **An unfinished step was read as the answer.** "18/24" and "6/36" have the same value as the answer. In the `check` run this caused 1 false rewrite.

Both are fixed and have tests. The `judge` step re-reads code's verdicts with the current engine, keeping Sonnet's saved verdicts, so every table above uses the fixed code. Code and Sonnet now agree on every reply, in all four runs. `check-2` is the rule-plus-check run with the fixed code.

**Tested** (`tests/test_hints.py`, 13 tests):
- exercises read from messages (and none in concept questions, references or lone numbers);
- the answer found in any form;
- unfinished fractions;
- answers among the exercise's own numbers going to the model;
- the student's own answer allowed;
- a rewrite that still has the answer losing those lines;
- model down;
- the bench bot's setting.

## Consequences

- **The student still sees the draft.** The API streams the tutor's words as they are written (`engine/api.py`). A rewritten reply arrives as the final message, but the student has already seen the draft stream past. Step 16's next part, "nothing unchecked on screen", holds the text until the checks pass. Until then the prompt rule is what keeps answers off the screen.
- **Cost:** about 0.5–2 s per turn and one small model call when code can't read the exercise (the replay above). The rule's own size wasn't measured; the token medians above move by a few hundred between runs either way.
- **Code's limits:** it judges by value, so an answer value that happens to appear in a step ("divide by 5" when x = 5) is sent to the model only when it is one of the exercise's own numbers. A coincidence elsewhere makes code rewrite a reply that was a hint. It errs towards a rewrite, which costs a second and gives the student another hint.
- **A wrong own answer** is not in the set. The rule says to name the step to look at again, not to give the right answer. Phase 4's practice loop will test it.
