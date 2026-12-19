# 0046. The Camillo tutor as a bot file

- Status: Accepted (built, tested and measured once)
- Date: 2026-12-02
- Step: Camillo Phase 2, "Tutor bot file"

## Context

Steps 13–16 measured the tutor through a stand-in built in code (`tutor_bot()` in `camillo/bench/bench_tokens.py`). The app only runs bots from `bots/*.yaml`, so the tutor was not in the app at all, and a student could not use it.

Two settings were never chosen for it:
- ADR 0041 left the context budget to be chosen "with trimming on, when the tutor's bot file is written";
- ADR 0042 left trimming to be turned on then.

## Decision

`bots/camillo_tutor.yaml`, each setting from the decision that measured it:

| Setting | Value | From |
| --- | --- | --- |
| `tools` | `search_knowledge`, `check_math` | ADR 0040 |
| `search_first` | on | ADR 0039 |
| `verify_answers` (the fact check) | on | Step 7; ADR 0037 kept it thinking |
| `thinking` | `always` | ADR 0037 |
| `trim_old_passages` | on | ADR 0042 |
| `context_budget_tokens` | 6,000 | this ADR |
| `hints_not_answers` | on | ADR 0044 |
| `knowledge` | the Prealgebra 2e collection, searched in English | ADRs 0033, 0034 |
| `system_prompt` | `TUTOR_PROMPT` + `CHECK_MATH_RULE` + `HINT_RULE`, exactly as measured | ADRs 0040, 0043, 0044 |

**The budget, 6,000:** above the largest agent prompt of the trimmed run (5,339 tokens, ADR 0042), so the budget should rarely leave a turn out, and equal to the engine's summarise threshold (ADR 0036).

**`tests/test_tutor_bot.py`** keeps the file and the measurements together:
- each setting has the value above;
- the prompt is exactly the benchmark's three constants;
- the file matches the benchmarks' stand-in on every shared field, so a change to one without the other fails;
- signed in through the real API, the tutor is in the bot list.

The conversation benchmark can now run the file itself: `bench_tokens conversation <label> --bot camillo_tutor`.

## Measured

`python -m camillo.bench.bench_tokens conversation tutor-file --bot camillo_tutor`: the 8-turn conversation in each language (the first 8 retrieval questions, ADR 0036), through the bot file, Haiku 5.5, 2026-12-02. Results are in `results/tokens_conversation.json`, next to the earlier runs on the stand-in.

| 8-turn conversation | before-15d | trimmed (ADR 0042) | **bot file** |
| --- | --- | --- | --- |
| Largest agent prompt, English / Roman Urdu | 6,469 / 6,575 | 4,969 / 5,339 | **5,658 / 5,478** |
| Earlier turns left out by the budget | – | – | 2 / 2 |
| Summaries | 2 / 3 | 0 / 1 | 1 / 2 |
| Pages found (of 8) | 6 / 5 | 6 / 6 | 6 / 5 |
| Tokens per turn, median | 11,845 / 13,670 | 11,067 / 10,848 | **19,856 / 18,185** |
| Replies rewritten as a hint | – | – | 2 / 0 |

- **The budget works as intended.** The largest prompt stayed under 6,000. The budget left out 2 earlier turns in each language, once each, and summaries still ran (1 and 2). Pages found is within one of every earlier run.
- **Tokens per turn are about 70% higher than in the trimmed run.** That is the most important number here, and **this run can't say why**. The bot file adds three things the trimmed run didn't have: the hint rule and the hint check (ADR 0044), and `check_math` (ADR 0040 measured +15% on its own). The trimmed run's records don't show whether `check_math` was on. Splitting the rise needs runs that change one setting at a time. One run per language, 8 turns: a hint.
- **The hint check fired on 2 of 16 textbook questions.**
  - q01, "If two friends share a pizza equally, how much does each one get?": a word problem with one answer. A hint is what the policy asks for.
  - q05, "How do I simplify a fraction like 10/15?": a judgement call. It asks *how*, around a specific fraction. Code read 10/15 as the exercise and found 2/3 in the reply. The hint set (ADR 0044) had no question shaped like this. Whether it should get the full worked example is a policy question for me to decide.

## Consequences

- **The tutor is in the app.** An admin grants it to a student (`manage_users grant <user> camillo_tutor`), and the student gets Step 16's checked answers only (ADR 0045).
- **The prompt now lives in two places,** the bot file and the benchmark's constants. The test fails if they differ. A later step can make the benchmark load the file and drop the constants.
- **Next to measure:** where the extra tokens per turn go, one setting at a time, before the pilot's cost estimate.
